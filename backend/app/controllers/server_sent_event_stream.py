import json
from collections.abc import Generator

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
# Written as soon as the stream opens. A WSGI server sends the response headers together with
# the first bytes of the body, so without it a client would not learn that the stream is open
# until the first event or heartbeat, up to 20 seconds later.
_STREAM_OPENED = ": stream opened\n\n"


def encode_server_sent_event(document_id: int, event: DocumentEvent) -> str:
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


class ServerSentEventStream:
    """The body of a streaming response: what one client receives for one document.

    It is an iterable with a `close` method rather than a plain generator, because the WSGI
    server calls `close` when the client goes away or the response ends, and that must release
    the subscription even if iteration never began (a generator that was never started runs
    none of its code when closed).

    Compromise: a thread of the server is occupied for as long as the stream is open, since
    the server is thread-per-connection (spec section 12). A client that disconnects is noticed
    only when the next write fails, which is at the latest one heartbeat later.
    """

    def __init__(
        self, subscription: EventSubscription, document_id: int, heartbeat_interval_seconds: float
    ) -> None:
        self._subscription = subscription
        self._document_id = document_id
        self._heartbeat_interval_seconds = heartbeat_interval_seconds

    def __iter__(self) -> Generator[str, None, None]:
        try:
            yield _STREAM_OPENED
            while True:
                try:
                    event = self._subscription.wait_for_next_event(self._heartbeat_interval_seconds)
                except EventSubscriptionClosedError:
                    return
                if event is None:
                    yield _HEARTBEAT
                    continue
                yield encode_server_sent_event(self._document_id, event)
                if event.closes_stream:
                    return
        finally:
            self.close()

    def close(self) -> None:
        self._subscription.close()
