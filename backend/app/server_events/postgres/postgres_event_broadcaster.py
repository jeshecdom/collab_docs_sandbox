import logging

from app.server_events.event_broadcaster import EventBroadcaster
from app.server_events.event_notification import decode_event_notification
from app.server_events.event_subscription import EventSubscription
from app.server_events.notification_channel import DOCUMENT_EVENTS_CHANNEL
from app.server_events.postgres.notification_event_loader import NotificationEventLoader
from app.server_events.postgres.postgres_notification_listener import (
    PostgresNotificationListener,
)
from app.server_events.subscriber_registry import SubscriberRegistry

logger = logging.getLogger(__name__)

# How long a new stream waits for the listener to be connected. The listener normally needs a
# few milliseconds after the application starts; the limit only keeps a request from hanging
# when the database is unreachable (the listener then closes the subscription once it connects).
_LISTENER_READY_TIMEOUT_SECONDS = 5.0


class PostgresEventBroadcaster(EventBroadcaster):
    """Delivers the events of every process that changes data to the streams of this one.

    Each events-service process has one instance, with one listener task. A notification
    published by the REST API reaches every instance through PostgreSQL, and each instance puts
    the event into the queue of its own subscriptions for that document.

    `start` and `stop` belong to the application's lifespan, and everything runs on the event
    loop of the process.
    """

    def __init__(self, connection_string: str, event_loader: NotificationEventLoader) -> None:
        self._event_loader = event_loader
        self._registry = SubscriberRegistry()
        self._listener = PostgresNotificationListener(
            connection_string,
            DOCUMENT_EVENTS_CHANNEL,
            on_notification=self._deliver_notification,
            on_events_possibly_missed=self._registry.close_all_subscriptions,
        )

    def start(self) -> None:
        self._listener.start()

    async def stop(self) -> None:
        """Stops the listener and ends every open stream."""
        await self._listener.stop()
        self._registry.close_all_subscriptions()

    async def subscribe(self, document_id: int, user_id: int) -> EventSubscription:
        # This wait is an optimization: removing it would leave the code correct. Correctness
        # comes from the listener, which every time its LISTEN becomes active closes the
        # subscriptions that exist at that moment, because they may have missed events
        # published before LISTEN was up. Their clients then reconnect and refetch the comments.
        # Without this wait, a subscription that arrives while the listener is not up yet (just
        # after startup, or while it reconnects) would be closed by that cleanup immediately,
        # forcing the client to subscribe again. Waiting first makes it register only once LISTEN
        # is active, so it is never closed on arrival. If the listener does not come up within
        # the timeout, the subscription is registered anyway and the cleanup closes it later.
        await self._listener.wait_until_listening(_LISTENER_READY_TIMEOUT_SECONDS)
        return self._registry.register_subscription(document_id, user_id)

    def count_open_subscriptions(self) -> int:
        return self._registry.count_open_subscriptions()

    async def _deliver_notification(self, payload: str) -> None:
        # Runs on the listener task, which must survive whatever one notification does.
        try:
            notification = decode_event_notification(payload)
            # Every process receives every notification, so most are for documents nobody
            # here has open; skipping them saves the query that loads the comment.
            if not self._registry.has_subscriptions_of_document(notification.document_id):
                return
            event = await self._event_loader.load_event(notification)
            if event is not None:
                self._registry.deliver_event(notification.document_id, event)
        except Exception:
            logger.exception("Could not deliver an event notification.")
