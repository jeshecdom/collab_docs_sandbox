"""The bytes a client receives, and when the stream ends. These tests use a short heartbeat
interval so the idle case does not wait 20 seconds."""

import json
from dataclasses import replace
from datetime import UTC, datetime
from itertools import islice

from app.controllers.server_sent_event_stream import (
    ServerSentEventStream,
    encode_server_sent_event,
)
from app.domain.comment_author import CommentAuthor
from app.domain.comment_view import CommentView
from app.domain.user_summary import UserSummary
from app.server_events.events import (
    AccessRevoked,
    CommentCreated,
    CommentDeleted,
    CommentUpdated,
    DocumentDeleted,
)
from app.server_events.in_memory_event_broadcaster import InMemoryEventBroadcaster

SHORT_HEARTBEAT_INTERVAL_SECONDS = 0.01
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
    comment = build_comment_view(last_edited_by=None)
    multi_line_comment = CommentView(
        **{**comment.__dict__, "body": "first line\nsecond line\r\nthird"}
    )

    text = encode_server_sent_event(7, CommentCreated(multi_line_comment))

    _, data = read_event_lines(text)
    assert data["body"] == "first line\nsecond line\r\nthird"
    assert text.count("\n") == 3


def test_a_body_with_non_ascii_characters_survives_the_round_trip() -> None:
    comment = build_comment_view(last_edited_by=None)
    emoji_comment = replace(comment, body="Nice 😀 — ñ")

    text = encode_server_sent_event(7, CommentCreated(emoji_comment))

    _, data = read_event_lines(text)
    assert data["body"] == "Nice 😀 — ñ"


# --- the stream ---


def open_stream(broadcaster: InMemoryEventBroadcaster, user_id: int = 42) -> ServerSentEventStream:
    subscription = broadcaster.subscribe(7, user_id)
    return ServerSentEventStream(subscription, 7, SHORT_HEARTBEAT_INTERVAL_SECONDS)


def test_the_stream_starts_with_a_comment_so_that_clients_see_it_open() -> None:
    broadcaster = InMemoryEventBroadcaster()
    stream = open_stream(broadcaster)

    first_chunk = next(iter(stream))

    assert first_chunk == STREAM_OPENED_LINE
    stream.close()


def test_events_are_written_in_the_order_they_were_published() -> None:
    broadcaster = InMemoryEventBroadcaster()
    stream = open_stream(broadcaster)
    broadcaster.deliver_event(7, CommentDeleted(comment_id=1))
    broadcaster.deliver_event(7, CommentDeleted(comment_id=2))

    chunks = list(islice(iter(stream), 3))

    assert chunks == [
        STREAM_OPENED_LINE,
        'event: comment.deleted\ndata: {"comment_id": 1}\n\n',
        'event: comment.deleted\ndata: {"comment_id": 2}\n\n',
    ]
    stream.close()


def test_a_heartbeat_is_written_when_no_event_arrives() -> None:
    broadcaster = InMemoryEventBroadcaster()
    stream = open_stream(broadcaster)

    chunks = list(islice(iter(stream), 3))

    assert chunks == [STREAM_OPENED_LINE, HEARTBEAT_LINE, HEARTBEAT_LINE]
    stream.close()


def test_the_stream_ends_after_the_document_is_deleted() -> None:
    broadcaster = InMemoryEventBroadcaster()
    stream = open_stream(broadcaster)
    broadcaster.deliver_event(7, DocumentDeleted())
    broadcaster.deliver_event(7, CommentDeleted(comment_id=1))

    chunks = list(stream)

    assert chunks == [STREAM_OPENED_LINE, 'event: document.deleted\ndata: {"document_id": 7}\n\n']


def test_the_stream_of_the_revoked_user_ends_after_the_revocation() -> None:
    broadcaster = InMemoryEventBroadcaster()
    stream = open_stream(broadcaster, user_id=51)
    broadcaster.deliver_event(7, AccessRevoked(user_id=51))

    chunks = list(stream)

    assert chunks == [STREAM_OPENED_LINE, 'event: access.revoked\ndata: {"document_id": 7}\n\n']


def test_the_stream_of_another_user_goes_on_after_a_revocation() -> None:
    broadcaster = InMemoryEventBroadcaster()
    stream = open_stream(broadcaster, user_id=42)
    broadcaster.deliver_event(7, AccessRevoked(user_id=51))

    chunks = list(islice(iter(stream), 2))

    assert chunks == [STREAM_OPENED_LINE, HEARTBEAT_LINE]
    stream.close()


def test_the_stream_ends_when_the_server_closes_the_subscription() -> None:
    broadcaster = InMemoryEventBroadcaster()
    subscription = broadcaster.subscribe(7, 42)
    stream = ServerSentEventStream(subscription, 7, SHORT_HEARTBEAT_INTERVAL_SECONDS)
    subscription.close()

    assert list(stream) == [STREAM_OPENED_LINE]


def test_a_finished_stream_releases_its_subscription() -> None:
    broadcaster = InMemoryEventBroadcaster()
    stream = open_stream(broadcaster)
    broadcaster.deliver_event(7, DocumentDeleted())

    list(stream)

    assert broadcaster.count_open_subscriptions() == 0


def test_closing_a_stream_that_is_being_read_releases_its_subscription() -> None:
    """What the web server does when the client closes the connection."""
    broadcaster = InMemoryEventBroadcaster()
    stream = open_stream(broadcaster)
    chunks = iter(stream)
    next(chunks)
    assert broadcaster.count_open_subscriptions() == 1

    chunks.close()

    assert broadcaster.count_open_subscriptions() == 0


def test_closing_a_stream_that_was_never_read_releases_its_subscription() -> None:
    """A generator that never started runs none of its code when closed, so the stream
    releases the subscription itself."""
    broadcaster = InMemoryEventBroadcaster()
    stream = open_stream(broadcaster)
    assert broadcaster.count_open_subscriptions() == 1

    stream.close()

    assert broadcaster.count_open_subscriptions() == 0
