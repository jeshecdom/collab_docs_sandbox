from abc import ABC, abstractmethod

from app.server_events.event_subscription import EventSubscription


class EventBroadcaster(ABC):
    """The receiving side of real-time events. It has no `publish`: events enter through the
    unit of work's `EventPublisher`, so that they follow the transaction."""

    @abstractmethod
    def subscribe(self, document_id: int, user_id: int) -> EventSubscription:
        """Opens a subscription to the events of one document.

        Compromise: the spec lists only `document_id`, but `access.revoked` must reach only
        the revoked user's streams, so the subscription has to know whose it is.
        """
