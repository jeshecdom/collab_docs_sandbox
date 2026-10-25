from abc import ABC, abstractmethod

from app.server_events.events import DocumentEvent


class EventSubscriptionClosedError(Exception):
    """The subscription is closed: by its owner, or by the server because it may have missed
    events. Either way the owner stops reading; a client that wants events again opens a new
    stream and refetches the comments, as the spec requires of every reconnect."""


class EventSubscription(ABC):
    """One open event stream's view of the events of one document.

    A subscription belongs to the event loop that created it: every method must be called
    from that loop's thread.
    """

    @abstractmethod
    async def wait_for_next_event(self, timeout_seconds: float) -> DocumentEvent | None:
        """Waits until an event arrives and returns it, or returns None after
        `timeout_seconds` without one.

        Raises EventSubscriptionClosedError once the subscription is closed, including when
        it is closed while this call is waiting.
        """

    @abstractmethod
    def close(self) -> None:
        """Releases the subscription. Safe to call more than once."""
