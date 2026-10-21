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

# How long the first subscriber of a process waits for the listener to be connected. The
# listener normally needs a few milliseconds; the limit only keeps a request from hanging
# when the database is unreachable (the listener then closes the subscription once it connects).
_LISTENER_READY_TIMEOUT_SECONDS = 5.0


class PostgresEventBroadcaster(EventBroadcaster):
    """Delivers the events of every server process to the streams of this one.

    Each process has one instance, with one listener thread. A notification published by any
    process reaches every instance through PostgreSQL, and each instance puts the event into
    the queue of its own subscriptions for that document.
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

    def subscribe(self, document_id: int, user_id: int) -> EventSubscription:
        # The thread starts on first use rather than at startup: a process that never serves
        # a stream (a test, a migration command) then never opens the extra connection, and
        # the thread is always created inside the worker process, not before gunicorn forks.
        self._listener.start()
        # Registering only after LISTEN is active means no event can slip by unseen.
        self._listener.wait_until_listening(_LISTENER_READY_TIMEOUT_SECONDS)
        return self._registry.register_subscription(document_id, user_id)

    def stop(self) -> None:
        """Stops the listener thread and ends every open stream. Used by tests and shutdown."""
        self._listener.stop()
        self._registry.close_all_subscriptions()

    def count_open_subscriptions(self) -> int:
        return self._registry.count_open_subscriptions()

    def _deliver_notification(self, payload: str) -> None:
        # Runs on the listener thread, which must survive whatever one notification does.
        try:
            notification = decode_event_notification(payload)
            # Every process receives every notification, so most are for documents nobody
            # here has open; skipping them saves the query that loads the comment.
            if not self._registry.has_subscriptions_of_document(notification.document_id):
                return
            event = self._event_loader.load_event(notification)
            if event is not None:
                self._registry.deliver_event(notification.document_id, event)
        except Exception:
            logger.exception("Could not deliver an event notification.")
