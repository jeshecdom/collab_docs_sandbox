import functools
import json
from collections.abc import AsyncIterator, MutableMapping
from typing import Any

from starlette.responses import StreamingResponse

from app.controllers.validation.comment_schemas import CommentResponse
from app.server_events.event_subscription import EventSubscription, EventSubscriptionClosedError
from app.server_events.events import (
    AccessRevoked,
    CommentCreated,
    CommentDeleted,
    CommentUpdated,
    DocumentDeleted,
    DocumentEvent,
)

# Lines starting with a colon are comments in the SSE format: clients ignore them, but they are
# written to the socket, which keeps proxies from closing an idle connection (spec section 12).
_HEARTBEAT = ": heartbeat\n\n"
# Written as soon as the stream opens. Servers and proxies may hold the response headers back
# until the first bytes of the body, so without it a client might not learn that the stream is
# open until the first event or heartbeat, up to 20 seconds later.
_STREAM_OPENED = ": stream opened\n\n"
# Only the events of the last moments are ever asked for again: every stream of a process gets
# the same event object, one after the other.
_ENCODED_EVENT_CACHE_SIZE = 128


@functools.lru_cache(maxsize=_ENCODED_EVENT_CACHE_SIZE)
def encode_server_sent_event(document_id: int, event: DocumentEvent) -> str:
    """The text a client receives for an event.

    Compromise: a pure function with a small cache, because with thousands of streams on one
    document the same event is written to every one of them, and encoding it once per stream
    would spend the event loop's time serializing the same comment thousands of times.
    """
    event_data = json.dumps(_build_event_data(document_id, event))
    return f"event: {event.event_type.value}\ndata: {event_data}\n\n"


def _build_event_data(document_id: int, event: DocumentEvent) -> dict[str, object]:
    match event:
        case CommentCreated(comment=comment) | CommentUpdated(comment=comment):
            return CommentResponse.from_comment_view(comment).model_dump()
        case CommentDeleted(comment_id=comment_id):
            return {"comment_id": comment_id}
        case DocumentDeleted() | AccessRevoked():
            return {"document_id": document_id}
        case _:
            raise TypeError(f"No wire format is defined for {type(event).__name__}.")


async def generate_server_sent_events(
    subscription: EventSubscription, document_id: int, heartbeat_interval_seconds: float
) -> AsyncIterator[str]:
    """What one client receives for one document, until the subscription closes or an event
    that ends the stream has been sent."""
    yield _STREAM_OPENED
    while True:
        try:
            event = await subscription.wait_for_next_event(heartbeat_interval_seconds)
        except EventSubscriptionClosedError:
            return
        if event is None:
            yield _HEARTBEAT
            continue
        yield encode_server_sent_event(document_id, event)
        if event.closes_stream:
            return


class ServerSentEventResponse(StreamingResponse):
    """A streaming response that releases its subscription however it ends.

    The generator cannot do that alone: one that is cancelled while suspended at a `yield`, or
    that never started, runs none of its cleanup code until the garbage collector gets to it.
    The response is awaited by the server for as long as the connection lasts, so a `finally`
    here runs when the client disconnects, when the server shuts down, and when the stream
    ends by itself.
    """

    def __init__(
        self,
        subscription: EventSubscription,
        document_id: int,
        heartbeat_interval_seconds: float,
    ) -> None:
        super().__init__(
            generate_server_sent_events(subscription, document_id, heartbeat_interval_seconds),
            media_type="text/event-stream",
            # Events must reach the client as they happen, not when a cache or proxy decides
            # to flush.
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
        self._subscription = subscription

    async def __call__(self, scope: MutableMapping[str, Any], receive: Any, send: Any) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            self._subscription.close()
