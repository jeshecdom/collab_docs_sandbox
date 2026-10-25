from app.server_events.event_broadcaster import EventBroadcaster
from app.server_events.event_subscription import EventSubscription
from app.server_events.events import DocumentEvent
from app.server_events.subscriber_registry import (
    DEFAULT_MAXIMUM_PENDING_EVENTS_PER_SUBSCRIPTION,
    SubscriberRegistry,
)


class InMemoryEventBroadcaster(EventBroadcaster):
    """For unit tests: events go straight to the subscriptions of this process.

    It has no database, so the events subscribers receive are exactly the ones the services
    published. The fake unit of work calls `deliver_event` when it commits, as PostgreSQL
    delivers a notification only when its transaction commits.

    Compromise: subscriptions live on one event loop, so a test that reads from one must be an
    async test, and the services it runs must run in that same thread (they do: the services
    are synchronous and a test calls them directly). Running a service in another thread would
    deliver events from that thread, which `asyncio.Queue` does not allow.
    """

    def __init__(
        self, maximum_pending_events: int = DEFAULT_MAXIMUM_PENDING_EVENTS_PER_SUBSCRIPTION
    ) -> None:
        self._registry = SubscriberRegistry(maximum_pending_events)
        # Everything delivered so far, so a test can state what happened without subscribing
        # before the operation.
        self.delivered_events: list[tuple[int, DocumentEvent]] = []

    async def subscribe(self, document_id: int, user_id: int) -> EventSubscription:
        return self._registry.register_subscription(document_id, user_id)

    def deliver_event(self, document_id: int, event: DocumentEvent) -> None:
        self.delivered_events.append((document_id, event))
        self._registry.deliver_event(document_id, event)

    def count_open_subscriptions(self) -> int:
        return self._registry.count_open_subscriptions()
