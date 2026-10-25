import asyncio

from app.domain.exceptions import DocumentNotFoundError
from app.repositories.unit_of_work import UnitOfWorkFactory
from app.server_events.event_notification import (
    AccessRevokedNotification,
    CommentNotification,
    DocumentDeletedNotification,
    EventNotification,
)
from app.server_events.events import (
    AccessRevoked,
    CommentCreated,
    CommentDeleted,
    CommentUpdated,
    DocumentDeleted,
    DocumentEvent,
    EventType,
)
from app.services.comment_view_builder import CommentViewBuilder


class NotificationEventLoader:
    """Turns the ids of a notification back into the event subscribers receive, loading the
    full comment for created and updated events."""

    def __init__(
        self, unit_of_work_factory: UnitOfWorkFactory, view_builder: CommentViewBuilder
    ) -> None:
        self._unit_of_work_factory = unit_of_work_factory
        self._view_builder = view_builder

    async def load_event(self, notification: EventNotification) -> DocumentEvent | None:
        """Returns None when the event is no longer worth sending: its comment or document
        was deleted since, and viewers learn that from the deletion event."""
        if isinstance(notification, DocumentDeletedNotification):
            return DocumentDeleted()
        if isinstance(notification, AccessRevokedNotification):
            return AccessRevoked(notification.user_id)
        if notification.event_type is EventType.COMMENT_DELETED:
            return CommentDeleted(notification.comment_id)
        # Compromise: the repositories are synchronous, and calling them on the event loop
        # would stop every stream of the process for as long as the query takes, so the query
        # runs in a worker thread.
        return await asyncio.to_thread(self._load_created_or_updated_comment_event, notification)

    def _load_created_or_updated_comment_event(
        self, notification: CommentNotification
    ) -> DocumentEvent | None:
        with self._unit_of_work_factory.create_unit_of_work() as unit_of_work:
            comment = unit_of_work.comments.find_comment_by_id(notification.comment_id)
            if comment is None:
                return None
            try:
                views = self._view_builder.build_comment_views(
                    unit_of_work, notification.document_id, [comment]
                )
            except DocumentNotFoundError:
                return None
        if notification.event_type is EventType.COMMENT_CREATED:
            return CommentCreated(views[0])
        return CommentUpdated(views[0])
