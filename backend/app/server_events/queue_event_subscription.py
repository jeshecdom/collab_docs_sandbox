import contextlib
import queue
import threading
from collections.abc import Callable

from app.server_events.event_subscription import EventSubscription, EventSubscriptionClosedError
from app.server_events.events import DocumentEvent


class _ClosingMarker:
    """Put into the queue to wake a reader that is blocked waiting for an event."""


_CLOSING_MARKER = _ClosingMarker()


class QueueEventSubscription(EventSubscription):
    """A subscription backed by an in-memory queue.

    One thread (the listener, or a test) offers events and another (the stream's) waits for
    them; `queue.Queue` is what makes that safe without further locking here.
    """

    def __init__(
        self,
        user_id: int,
        maximum_pending_events: int,
        on_closed: Callable[["QueueEventSubscription"], None],
    ) -> None:
        self.user_id = user_id
        self._pending_events: queue.Queue[DocumentEvent | _ClosingMarker] = queue.Queue(
            maxsize=maximum_pending_events
        )
        self._closed = threading.Event()
        self._on_closed = on_closed

    def offer_event(self, event: DocumentEvent) -> None:
        """Called by the thread that receives events, which must never wait for a slow client.

        A client that falls so far behind that the queue is full has missed events either way,
        so its subscription is closed: the client reconnects and refetches the comments, which
        is cheaper than holding an ever-growing backlog in memory.
        """
        if self._closed.is_set():
            return
        try:
            self._pending_events.put_nowait(event)
        except queue.Full:
            self.close()

    def wait_for_next_event(self, timeout_seconds: float) -> DocumentEvent | None:
        self._raise_if_closed()
        try:
            next_item = self._pending_events.get(timeout=timeout_seconds)
        except queue.Empty:
            return None
        # Events still queued when the subscription closed are dropped on purpose: a reader
        # that was told to stop must not keep going on a backlog.
        if isinstance(next_item, _ClosingMarker) or self._closed.is_set():
            raise EventSubscriptionClosedError("The subscription is closed.")
        return next_item

    def close(self) -> None:
        self._closed.set()
        # A full queue means the reader is not blocked in `get`, so it needs no wake-up: it sees
        # the closed flag the next time it calls wait_for_next_event.
        with contextlib.suppress(queue.Full):
            self._pending_events.put_nowait(_CLOSING_MARKER)
        self._on_closed(self)

    def _raise_if_closed(self) -> None:
        if self._closed.is_set():
            raise EventSubscriptionClosedError("The subscription is closed.")
