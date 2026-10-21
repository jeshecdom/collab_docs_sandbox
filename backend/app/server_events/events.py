"""The events a document emits when its comments or access change (spec section 12).

An event does not carry the id of its document: the document is passed next to it wherever
an event travels (`EventPublisher.publish`, `EventBroadcaster.subscribe`), so the two can
never disagree.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import ClassVar

from app.domain.comment_view import CommentView


class EventType(StrEnum):
    """The names clients see, both on the event stream and in the notification payload."""

    COMMENT_CREATED = "comment.created"
    COMMENT_UPDATED = "comment.updated"
    COMMENT_DELETED = "comment.deleted"
    DOCUMENT_DELETED = "document.deleted"
    ACCESS_REVOKED = "access.revoked"


@dataclass(frozen=True)
class DocumentEvent:
    """Something that happened to a document and that its viewers must hear about."""

    event_type: ClassVar[EventType]
    # Whether the server ends a stream once it has sent this event: afterwards the stream has
    # nothing more to say, because the document is gone or the viewer lost access to it.
    closes_stream: ClassVar[bool] = False

    def is_visible_to_user(self, user_id: int) -> bool:
        """Whether a stream opened by this user receives the event. Most events go to every
        viewer of the document."""
        return True


@dataclass(frozen=True)
class CommentCreated(DocumentEvent):
    event_type = EventType.COMMENT_CREATED

    comment: CommentView


@dataclass(frozen=True)
class CommentUpdated(DocumentEvent):
    event_type = EventType.COMMENT_UPDATED

    comment: CommentView


@dataclass(frozen=True)
class CommentDeleted(DocumentEvent):
    event_type = EventType.COMMENT_DELETED

    comment_id: int


@dataclass(frozen=True)
class DocumentDeleted(DocumentEvent):
    event_type = EventType.DOCUMENT_DELETED
    closes_stream = True


@dataclass(frozen=True)
class AccessRevoked(DocumentEvent):
    """Only the user who lost access hears about it; the other viewers are unaffected."""

    event_type = EventType.ACCESS_REVOKED
    closes_stream = True

    user_id: int

    def is_visible_to_user(self, user_id: int) -> bool:
        return user_id == self.user_id
