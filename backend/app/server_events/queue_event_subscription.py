import asyncio
import contextlib
from collections.abc import Callable

from app.server_events.event_subscription import EventSubscription, EventSubscriptionClosedError
from app.server_events.events import DocumentEvent


class _ClosingMarker:
    """Put into the queue to wake a reader that is blocked waiting for an event.

    A reader waiting on an empty queue sits inside `asyncio.Queue.get()` and does not look at
    the `_is_closed` flag until `get` returns, which without this marker would be when an
    event arrives or the timeout expires. The stream's timeout is the 20-second heartbeat.
    Closing the subscription therefore also puts this marker into the queue, so that `get`
    returns at once and the reader finds out immediately that the subscription is closed.

    For example, when the listener loses its database connection and closes every
    subscription, the streams waiting for events on empty queues are woken by this marker, so
    their clients can reconnect and refetch the comments straight away instead of up to 20
    seconds later.

    The marker is not needed when the queue is full, because a reader is then not waiting:
    `get` returns a queued event right away and the reader sees the `_is_closed` flag.
    """


_CLOSING_MARKER = _ClosingMarker()


class QueueEventSubscription(EventSubscription):
    """A subscription backed by an `asyncio.Queue`.

    Everything runs on one event loop, in one thread: the listener offers events and the
    stream's generator waits for them, and neither can interrupt the other between two
    `await`s, so no locking is needed. Calling `offer_event` or `close` from another thread
    would be a bug, because `asyncio.Queue` is not thread-safe.
    """

    def __init__(
        self,
        user_id: int,
        maximum_pending_events: int,
        on_closed: Callable[["QueueEventSubscription"], None],
    ) -> None:
        self.user_id = user_id
        self._pending_events: asyncio.Queue[DocumentEvent | _ClosingMarker] = asyncio.Queue(
            maxsize=maximum_pending_events
        )
        self._is_closed = False
        self._on_closed = on_closed

    def offer_event(self, event: DocumentEvent) -> None:
        """Called by the listener, which must never wait for a slow client.

        A client that falls so far behind that the queue is full has missed events either way,
        so its subscription is closed: the client reconnects and refetches the comments, which
        is cheaper than holding an ever-growing backlog in memory.
        """
        if self._is_closed:
            return
        try:
            self._pending_events.put_nowait(event)
        except asyncio.QueueFull:
            self.close()

    async def wait_for_next_event(self, timeout_seconds: float) -> DocumentEvent | None:
        if self._is_closed:
            raise EventSubscriptionClosedError("The subscription is closed.")
        try:
            async with asyncio.timeout(timeout_seconds):
                next_item = await self._pending_events.get()
        except TimeoutError:
            return None
        # Events still queued when the subscription closed are dropped on purpose: a reader
        # that was told to stop must not keep going on a backlog.
        if isinstance(next_item, _ClosingMarker) or self._is_closed:
            raise EventSubscriptionClosedError("The subscription is closed.")
        return next_item

    def close(self) -> None:
        self._is_closed = True
        # A full queue means the reader is not waiting in `get`, so it needs no wake-up: it
        # sees the closed flag the next time it calls wait_for_next_event.
        with contextlib.suppress(asyncio.QueueFull):
            self._pending_events.put_nowait(_CLOSING_MARKER)
        self._on_closed(self)
