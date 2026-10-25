"""The bytes a client receives, when the stream ends, and that its subscription is released
however it ends. The response is driven with a fake ASGI `receive` and `send`, as a server
would drive it."""

import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import pytest

from app.domain.comment_author import CommentAuthor
from app.domain.comment_view import CommentView
from app.domain.user_summary import UserSummary
from app.events_application.server_sent_events import (
    ServerSentEventResponse,
    encode_server_sent_event,
    generate_server_sent_events,
)
from app.server_events.events import (
    AccessRevoked,
    CommentCreated,
    CommentDeleted,
    CommentUpdated,
    DocumentDeleted,
)
from app.server_events.in_memory_event_broadcaster import InMemoryEventBroadcaster

pytestmark = pytest.mark.anyio

SHORT_HEARTBEAT_INTERVAL_SECONDS = 0.01
LONG_HEARTBEAT_INTERVAL_SECONDS = 60
TIMEOUT_IN_SECONDS = 10
STREAM_OPENED_LINE = ": stream opened\n\n"
HEARTBEAT_LINE = ": heartbeat\n\n"


def build_comment_view(last_edited_by: UserSummary | None) -> CommentView:
    return CommentView(
        comment_id=103,
        document_id=7,
        author=CommentAuthor(user_id=51, username="bob", participant_number=2),
        start_offset=10,
        end_offset=21,
        selected_text="sample text",
        body="Could we use a real example here?",
        created_at=datetime(2026, 10, 5, 10, 15, tzinfo=UTC),
        last_edited_at=None if last_edited_by is None else datetime(2026, 10, 5, 11, 0, tzinfo=UTC),
        last_edited_by=last_edited_by,
    )


def read_event_lines(text: str) -> tuple[str, dict[str, object]]:
    """Splits one encoded event into its name and parsed data, checking the frame."""
    event_line, data_line, blank_line = text.split("\n")[0:3]
    assert text.endswith("\n\n")
    assert blank_line == ""
    assert event_line.startswith("event: ")
    assert data_line.startswith("data: ")
    return event_line.removeprefix("event: "), json.loads(data_line.removeprefix("data: "))


# --- the wire format ---


def test_a_deleted_comment_is_written_as_in_the_spec() -> None:
    text = encode_server_sent_event(7, CommentDeleted(comment_id=103))

    assert text == 'event: comment.deleted\ndata: {"comment_id": 103}\n\n'


def test_a_created_comment_is_written_with_the_full_comment_object() -> None:
    text = encode_server_sent_event(7, CommentCreated(build_comment_view(last_edited_by=None)))

    name, data = read_event_lines(text)
    assert name == "comment.created"
    assert data == {
        "comment_id": 103,
        "document_id": 7,
        "author": {"user_id": 51, "username": "bob", "participant_number": 2},
        "start_offset": 10,
        "end_offset": 21,
        "selected_text": "sample text",
        "body": "Could we use a real example here?",
        "created_at": "2026-10-05T10:15:00Z",
        "last_edited_at": None,
        "last_edited_by": None,
    }


def test_an_updated_comment_shows_who_edited_it() -> None:
    editor = UserSummary(user_id=42, username="alice")

    text = encode_server_sent_event(7, CommentUpdated(build_comment_view(last_edited_by=editor)))

    name, data = read_event_lines(text)
    assert name == "comment.updated"
    assert data["last_edited_at"] == "2026-10-05T11:00:00Z"
    assert data["last_edited_by"] == {"user_id": 42, "username": "alice"}


def test_a_deleted_document_is_written_with_the_document_id() -> None:
    text = encode_server_sent_event(7, DocumentDeleted())

    assert text == 'event: document.deleted\ndata: {"document_id": 7}\n\n'


def test_a_revocation_is_written_with_the_document_id_and_not_the_user() -> None:
    text = encode_server_sent_event(7, AccessRevoked(user_id=51))

    assert text == 'event: access.revoked\ndata: {"document_id": 7}\n\n'


def test_a_body_with_line_breaks_stays_on_one_data_line() -> None:
    comment = replace(
        build_comment_view(last_edited_by=None), body="first line\nsecond line\r\nthird"
    )

    text = encode_server_sent_event(7, CommentCreated(comment))

    _, data = read_event_lines(text)
    assert data["body"] == "first line\nsecond line\r\nthird"
    assert text.count("\n") == 3


def test_a_body_with_non_ascii_characters_survives_the_round_trip() -> None:
    comment = replace(build_comment_view(last_edited_by=None), body="Nice 😀 — ñ")

    text = encode_server_sent_event(7, CommentCreated(comment))

    _, data = read_event_lines(text)
    assert data["body"] == "Nice 😀 — ñ"


def test_the_same_event_is_encoded_once_however_many_streams_write_it() -> None:
    """Thousands of streams of one document write one event, so encoding is cached."""
    event = CommentCreated(build_comment_view(last_edited_by=None))
    encode_server_sent_event.cache_clear()

    texts = [encode_server_sent_event(7, event) for _ in range(5)]

    assert len(set(texts)) == 1
    assert encode_server_sent_event.cache_info().misses == 1
    assert encode_server_sent_event.cache_info().hits == 4


# --- the generator ---


async def collect(generator: Any, count: int | None = None) -> list[str]:
    chunks: list[str] = []
    async for chunk in generator:
        chunks.append(chunk)
        if count is not None and len(chunks) == count:
            break
    return chunks


async def test_the_stream_starts_with_a_comment_so_that_clients_see_it_open() -> None:
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 42)

    chunks = await collect(
        generate_server_sent_events(subscription, 7, SHORT_HEARTBEAT_INTERVAL_SECONDS), count=1
    )

    assert chunks == [STREAM_OPENED_LINE]


async def test_events_are_written_in_the_order_they_were_published() -> None:
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 42)
    broadcaster.deliver_event(7, CommentDeleted(comment_id=1))
    broadcaster.deliver_event(7, CommentDeleted(comment_id=2))

    chunks = await collect(
        generate_server_sent_events(subscription, 7, SHORT_HEARTBEAT_INTERVAL_SECONDS), count=3
    )

    assert chunks == [
        STREAM_OPENED_LINE,
        'event: comment.deleted\ndata: {"comment_id": 1}\n\n',
        'event: comment.deleted\ndata: {"comment_id": 2}\n\n',
    ]


async def test_a_heartbeat_is_written_when_no_event_arrives() -> None:
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 42)

    chunks = await collect(
        generate_server_sent_events(subscription, 7, SHORT_HEARTBEAT_INTERVAL_SECONDS), count=3
    )

    assert chunks == [STREAM_OPENED_LINE, HEARTBEAT_LINE, HEARTBEAT_LINE]


async def test_the_stream_ends_after_the_document_is_deleted() -> None:
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 42)
    broadcaster.deliver_event(7, DocumentDeleted())
    broadcaster.deliver_event(7, CommentDeleted(comment_id=1))

    chunks = await collect(
        generate_server_sent_events(subscription, 7, SHORT_HEARTBEAT_INTERVAL_SECONDS)
    )

    assert chunks == [STREAM_OPENED_LINE, 'event: document.deleted\ndata: {"document_id": 7}\n\n']


async def test_the_stream_of_the_revoked_user_ends_after_the_revocation() -> None:
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 51)
    broadcaster.deliver_event(7, AccessRevoked(user_id=51))

    chunks = await collect(
        generate_server_sent_events(subscription, 7, SHORT_HEARTBEAT_INTERVAL_SECONDS)
    )

    assert chunks == [STREAM_OPENED_LINE, 'event: access.revoked\ndata: {"document_id": 7}\n\n']


async def test_the_stream_of_another_user_goes_on_after_a_revocation() -> None:
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 42)
    broadcaster.deliver_event(7, AccessRevoked(user_id=51))

    chunks = await collect(
        generate_server_sent_events(subscription, 7, SHORT_HEARTBEAT_INTERVAL_SECONDS), count=2
    )

    assert chunks == [STREAM_OPENED_LINE, HEARTBEAT_LINE]


async def test_the_stream_ends_when_the_server_closes_the_subscription() -> None:
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 42)
    subscription.close()

    chunks = await collect(
        generate_server_sent_events(subscription, 7, SHORT_HEARTBEAT_INTERVAL_SECONDS)
    )

    assert chunks == [STREAM_OPENED_LINE]


# --- the response, as a server drives it ---


class FakeAsgiConnection:
    """Plays the server's side of one HTTP connection."""

    def __init__(self) -> None:
        self.sent_messages: list[dict[str, Any]] = []
        self._client_has_disconnected = asyncio.Event()
        self._fail_sending_with: OSError | None = None

    def disconnect_client(self) -> None:
        self._client_has_disconnected.set()

    def fail_sending_with(self, error: OSError) -> None:
        self._fail_sending_with = error

    async def receive(self) -> dict[str, Any]:
        await self._client_has_disconnected.wait()
        return {"type": "http.disconnect"}

    async def send(self, message: dict[str, Any]) -> None:
        if self._fail_sending_with is not None:
            raise self._fail_sending_with
        self.sent_messages.append(message)

    @property
    def sent_text(self) -> str:
        return "".join(
            message["body"].decode("utf-8")
            for message in self.sent_messages
            if message["type"] == "http.response.body"
        )


def build_asgi_scope() -> dict[str, Any]:
    return {"type": "http", "asgi": {"spec_version": "2.3"}, "method": "GET"}


async def test_the_response_declares_an_event_stream_that_nothing_may_buffer() -> None:
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 42)

    response = ServerSentEventResponse(subscription, 7, LONG_HEARTBEAT_INTERVAL_SECONDS)

    assert response.media_type == "text/event-stream"
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"
    subscription.close()


async def test_a_response_that_ends_by_itself_releases_its_subscription() -> None:
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 42)
    broadcaster.deliver_event(7, DocumentDeleted())
    connection = FakeAsgiConnection()
    response = ServerSentEventResponse(subscription, 7, LONG_HEARTBEAT_INTERVAL_SECONDS)

    await response(build_asgi_scope(), connection.receive, connection.send)

    assert connection.sent_text == (
        STREAM_OPENED_LINE + 'event: document.deleted\ndata: {"document_id": 7}\n\n'
    )
    assert broadcaster.count_open_subscriptions() == 0


async def test_a_client_that_disconnects_releases_its_subscription_at_once() -> None:
    """Not at the next heartbeat: the heartbeat interval here is a minute."""
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 42)
    connection = FakeAsgiConnection()
    response = ServerSentEventResponse(subscription, 7, LONG_HEARTBEAT_INTERVAL_SECONDS)
    streaming = asyncio.create_task(
        response(build_asgi_scope(), connection.receive, connection.send)
    )
    await asyncio.sleep(0.05)
    assert broadcaster.count_open_subscriptions() == 1

    connection.disconnect_client()
    await asyncio.wait_for(streaming, timeout=TIMEOUT_IN_SECONDS)

    assert broadcaster.count_open_subscriptions() == 0


async def test_a_write_to_a_connection_that_is_gone_releases_the_subscription() -> None:
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 42)
    connection = FakeAsgiConnection()
    connection.fail_sending_with(ConnectionResetError("The client went away."))
    response = ServerSentEventResponse(subscription, 7, LONG_HEARTBEAT_INTERVAL_SECONDS)

    with pytest.raises(ConnectionResetError):
        await response(build_asgi_scope(), connection.receive, connection.send)

    assert broadcaster.count_open_subscriptions() == 0


async def test_a_response_that_the_server_cancels_releases_its_subscription() -> None:
    """What the server does to the streams still open when it shuts down."""
    broadcaster = InMemoryEventBroadcaster()
    subscription = await broadcaster.subscribe(7, 42)
    connection = FakeAsgiConnection()
    response = ServerSentEventResponse(subscription, 7, LONG_HEARTBEAT_INTERVAL_SECONDS)
    streaming = asyncio.create_task(
        response(build_asgi_scope(), connection.receive, connection.send)
    )
    await asyncio.sleep(0.05)

    streaming.cancel()
    with pytest.raises(asyncio.CancelledError):
        await streaming

    assert broadcaster.count_open_subscriptions() == 0
