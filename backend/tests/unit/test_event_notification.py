import json
from datetime import UTC, datetime

import pytest

from app.domain.comment_author import CommentAuthor
from app.domain.comment_view import CommentView
from app.server_events.event_notification import (
    AccessRevokedNotification,
    CommentNotification,
    DocumentDeletedNotification,
    InvalidEventNotificationError,
    decode_event_notification,
    encode_event_notification,
)
from app.server_events.events import (
    AccessRevoked,
    CommentCreated,
    CommentDeleted,
    CommentUpdated,
    DocumentDeleted,
    EventType,
)

# NOTIFY payloads are limited to about 8000 bytes (spec section 12).
NOTIFY_PAYLOAD_LIMIT_IN_BYTES = 8000


def build_comment_view(comment_id: int, body: str) -> CommentView:
    return CommentView(
        comment_id=comment_id,
        document_id=7,
        author=CommentAuthor(user_id=51, username="bob", participant_number=2),
        start_offset=10,
        end_offset=21,
        selected_text="sample text",
        body=body,
        created_at=datetime(2026, 10, 5, 10, 15, tzinfo=UTC),
        last_edited_at=None,
        last_edited_by=None,
    )


def test_a_created_comment_is_announced_by_its_ids_only() -> None:
    payload = encode_event_notification(7, CommentCreated(build_comment_view(42, "A body")))

    assert payload == '{"type":"comment.created","document_id":7,"comment_id":42}'


def test_an_updated_comment_is_announced_by_its_ids_only() -> None:
    payload = encode_event_notification(7, CommentUpdated(build_comment_view(42, "A body")))

    assert json.loads(payload) == {"type": "comment.updated", "document_id": 7, "comment_id": 42}


def test_a_deleted_comment_is_announced_by_its_id() -> None:
    payload = encode_event_notification(7, CommentDeleted(comment_id=103))

    assert json.loads(payload) == {"type": "comment.deleted", "document_id": 7, "comment_id": 103}


def test_a_deleted_document_is_announced_by_its_id() -> None:
    payload = encode_event_notification(7, DocumentDeleted())

    assert json.loads(payload) == {"type": "document.deleted", "document_id": 7}


def test_a_revocation_names_the_user_who_lost_access() -> None:
    payload = encode_event_notification(7, AccessRevoked(user_id=51))

    assert json.loads(payload) == {"type": "access.revoked", "document_id": 7, "user_id": 51}


def test_the_payload_stays_small_however_long_the_comment_is() -> None:
    comment = build_comment_view(42, "x" * 2000)

    payload = encode_event_notification(7, CommentCreated(comment))

    assert len(payload.encode("utf-8")) < NOTIFY_PAYLOAD_LIMIT_IN_BYTES
    assert "xxx" not in payload


def test_a_comment_notification_is_decoded() -> None:
    notification = decode_event_notification(
        '{"type":"comment.updated","document_id":7,"comment_id":42}'
    )

    assert notification == CommentNotification(EventType.COMMENT_UPDATED, 7, 42)


def test_a_comment_deletion_notification_is_decoded() -> None:
    notification = decode_event_notification(
        '{"type":"comment.deleted","document_id":7,"comment_id":103}'
    )

    assert notification == CommentNotification(EventType.COMMENT_DELETED, 7, 103)


def test_a_document_deletion_notification_is_decoded() -> None:
    notification = decode_event_notification('{"type":"document.deleted","document_id":7}')

    assert notification == DocumentDeletedNotification(7)


def test_a_revocation_notification_is_decoded() -> None:
    notification = decode_event_notification(
        '{"type":"access.revoked","document_id":7,"user_id":51}'
    )

    assert notification == AccessRevokedNotification(7, 51)


@pytest.mark.parametrize(
    "payload",
    [
        "not json",
        "[]",
        '"comment.created"',
        "{}",
        '{"type":"comment.exploded","document_id":7,"comment_id":1}',
        '{"type":"comment.created","comment_id":1}',
        '{"type":"comment.created","document_id":7}',
        '{"type":"comment.created","document_id":"7","comment_id":1}',
        '{"type":"comment.created","document_id":true,"comment_id":1}',
        '{"type":"access.revoked","document_id":7}',
    ],
)
def test_a_payload_that_is_not_a_notification_is_rejected(payload: str) -> None:
    with pytest.raises(InvalidEventNotificationError):
        decode_event_notification(payload)
