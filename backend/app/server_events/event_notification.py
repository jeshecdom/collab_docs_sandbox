"""The notification PostgreSQL carries between server processes (spec section 12): the channel
it travels on and the payload it holds.

NOTIFY payloads are limited to about 8000 bytes, so a notification names what changed by id
only and the receiving process loads the rest.
"""

import json
from dataclasses import dataclass

from app.server_events.events import (
    AccessRevoked,
    CommentCreated,
    CommentDeleted,
    CommentUpdated,
    DocumentDeleted,
    DocumentEvent,
    EventType,
)

# The PostgreSQL channel every events-service process listens on and every publisher notifies.
DOCUMENT_EVENTS_CHANNEL = "document_events"

_TYPE_KEY = "type"
_DOCUMENT_ID_KEY = "document_id"
_COMMENT_ID_KEY = "comment_id"
_USER_ID_KEY = "user_id"


class InvalidEventNotificationError(Exception):
    """A payload that is not one of the shapes `encode_event_notification` writes."""


@dataclass(frozen=True)
class CommentNotification:
    """A comment was created, updated or deleted."""

    event_type: EventType
    document_id: int
    comment_id: int


@dataclass(frozen=True)
class DocumentDeletedNotification:
    document_id: int


@dataclass(frozen=True)
class AccessRevokedNotification:
    document_id: int
    user_id: int


EventNotification = CommentNotification | DocumentDeletedNotification | AccessRevokedNotification


def encode_event_notification(document_id: int, event: DocumentEvent) -> str:
    match event:
        case CommentCreated(comment=comment) | CommentUpdated(comment=comment):
            payload: dict[str, object] = {_COMMENT_ID_KEY: comment.comment_id}
        case CommentDeleted(comment_id=comment_id):
            payload = {_COMMENT_ID_KEY: comment_id}
        case DocumentDeleted():
            payload = {}
        case AccessRevoked(user_id=user_id):
            payload = {_USER_ID_KEY: user_id}
        case _:
            raise TypeError(f"No notification is defined for {type(event).__name__}.")
    return json.dumps(
        {_TYPE_KEY: event.event_type.value, _DOCUMENT_ID_KEY: document_id, **payload},
        separators=(",", ":"),
    )


def decode_event_notification(payload: str) -> EventNotification:
    try:
        data = json.loads(payload)
        event_type = EventType(data[_TYPE_KEY])
        document_id = _read_integer(data, _DOCUMENT_ID_KEY)
        if event_type is EventType.DOCUMENT_DELETED:
            return DocumentDeletedNotification(document_id)
        if event_type is EventType.ACCESS_REVOKED:
            return AccessRevokedNotification(document_id, _read_integer(data, _USER_ID_KEY))
        return CommentNotification(event_type, document_id, _read_integer(data, _COMMENT_ID_KEY))
    except (ValueError, KeyError, TypeError) as error:
        raise InvalidEventNotificationError("Unreadable event notification.") from error


def _read_integer(data: dict[str, object], key: str) -> int:
    value = data[key]
    # bool is a subclass of int, but `true` is not an id.
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"{key} must be an integer.")
    return value
