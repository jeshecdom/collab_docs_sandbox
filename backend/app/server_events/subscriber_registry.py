import threading

from app.server_events.event_subscription import EventSubscription
from app.server_events.events import DocumentEvent
from app.server_events.queue_event_subscription import QueueEventSubscription

DEFAULT_MAXIMUM_PENDING_EVENTS_PER_SUBSCRIPTION = 1000


class SubscriberRegistry:
    """The open subscriptions of this process, grouped by document.

    Shared by the thread that receives events and by every request thread that opens or closes
    a stream, so every access to the dictionary happens under one lock. The lock is held only
    to read or change the dictionary, never while an event is handed to a subscription or a
    subscription is closed: closing calls back into this class, and holding the lock then
    would deadlock.
    """

    def __init__(
        self,
        maximum_pending_events: int = DEFAULT_MAXIMUM_PENDING_EVENTS_PER_SUBSCRIPTION,
    ) -> None:
        self._maximum_pending_events = maximum_pending_events
        self._lock = threading.Lock()
        self._subscriptions_by_document_id: dict[int, set[QueueEventSubscription]] = {}

    def register_subscription(self, document_id: int, user_id: int) -> EventSubscription:
        subscription = QueueEventSubscription(
            user_id,
            self._maximum_pending_events,
            on_closed=lambda closed_subscription: self._unregister(
                document_id, closed_subscription
            ),
        )
        with self._lock:
            self._subscriptions_by_document_id.setdefault(document_id, set()).add(subscription)
        return subscription

    def deliver_event(self, document_id: int, event: DocumentEvent) -> None:
        # A copy, so that the loop below can deliver to each subscription while other threads add
        # and remove subscriptions. Delivering happens outside the lock because a full queue
        # makes `offer_event` close the subscription, which calls back into this class.
        with self._lock:
            subscriptions_of_document = list(
                self._subscriptions_by_document_id.get(document_id, ())
            )
        for subscription in subscriptions_of_document:
            if event.is_visible_to_user(subscription.user_id):
                subscription.offer_event(event)

    def has_subscriptions_of_document(self, document_id: int) -> bool:
        with self._lock:
            return bool(self._subscriptions_by_document_id.get(document_id))

    def count_open_subscriptions(self) -> int:
        with self._lock:
            return sum(
                len(subscriptions) for subscriptions in self._subscriptions_by_document_id.values()
            )

    def close_all_subscriptions(self) -> None:
        """Used when events may have been lost: the owners reconnect and refetch."""
        all_subscriptions: list[QueueEventSubscription] = []
        with self._lock:
            for subscriptions_of_document in self._subscriptions_by_document_id.values():
                all_subscriptions.extend(subscriptions_of_document)
        for subscription in all_subscriptions:
            subscription.close()

    def _unregister(self, document_id: int, subscription: QueueEventSubscription) -> None:
        with self._lock:
            subscriptions = self._subscriptions_by_document_id.get(document_id)
            if subscriptions is None:
                return
            subscriptions.discard(subscription)
            if not subscriptions:
                del self._subscriptions_by_document_id[document_id]
