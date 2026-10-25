import pytest

from app.domain.exceptions import DocumentNotFoundError
from app.repositories.unit_of_work import UnitOfWorkFactory
from app.server_events.event_notification import (
    AccessRevokedNotification,
    CommentNotification,
    DocumentDeletedNotification,
)
from app.server_events.events import (
    AccessRevoked,
    CommentCreated,
    CommentDeleted,
    CommentUpdated,
    DocumentDeleted,
    EventType,
)
from app.server_events.postgres.notification_event_loader import NotificationEventLoader
from app.services.comment_view_builder import CommentViewBuilder
from tests.integration.builders import FIXED_TIME, add_comment, add_document, add_user

pytestmark = pytest.mark.anyio

NOT_AN_EXISTING_COMMENT_ID = 888888


@pytest.fixture
def event_loader(unit_of_work_factory: UnitOfWorkFactory) -> NotificationEventLoader:
    return NotificationEventLoader(unit_of_work_factory, CommentViewBuilder())


async def test_a_created_comment_is_loaded_in_full(
    unit_of_work_factory: UnitOfWorkFactory, event_loader: NotificationEventLoader
) -> None:
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        alice = add_user(unit_of_work, "alice")
        document = add_document(unit_of_work, alice, content="Hello, world!")
        comment = add_comment(
            unit_of_work,
            document,
            alice,
            body="Which world?",
            start_offset=7,
            end_offset=12,
            selected_text="world",
        )
        unit_of_work.commit()

    event = await event_loader.load_event(
        CommentNotification(EventType.COMMENT_CREATED, document.document_id, comment.comment_id)
    )

    assert isinstance(event, CommentCreated)
    assert event.comment.comment_id == comment.comment_id
    assert event.comment.document_id == document.document_id
    assert event.comment.author.username == "alice"
    assert event.comment.author.participant_number == 1
    assert (event.comment.start_offset, event.comment.end_offset) == (7, 12)
    assert event.comment.selected_text == "world"
    assert event.comment.body == "Which world?"
    assert event.comment.created_at == FIXED_TIME


async def test_an_updated_comment_is_loaded_as_it_is_now(
    unit_of_work_factory: UnitOfWorkFactory, event_loader: NotificationEventLoader
) -> None:
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        alice = add_user(unit_of_work, "alice")
        document = add_document(unit_of_work, alice)
        comment = add_comment(unit_of_work, document, alice, body="Before")
        unit_of_work.comments.update_comment_body(
            comment.comment_id, "After", FIXED_TIME, alice.user_id
        )
        unit_of_work.commit()

    event = await event_loader.load_event(
        CommentNotification(EventType.COMMENT_UPDATED, document.document_id, comment.comment_id)
    )

    assert isinstance(event, CommentUpdated)
    assert event.comment.body == "After"
    assert event.comment.last_edited_at == FIXED_TIME
    assert event.comment.last_edited_by is not None
    assert event.comment.last_edited_by.username == "alice"


async def test_a_comment_deleted_since_is_not_loaded(
    unit_of_work_factory: UnitOfWorkFactory, event_loader: NotificationEventLoader
) -> None:
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        alice = add_user(unit_of_work, "alice")
        document = add_document(unit_of_work, alice)
        unit_of_work.commit()

    event = await event_loader.load_event(
        CommentNotification(
            EventType.COMMENT_CREATED, document.document_id, NOT_AN_EXISTING_COMMENT_ID
        )
    )

    assert event is None


async def test_a_deleted_comment_needs_no_loading(event_loader: NotificationEventLoader) -> None:
    event = await event_loader.load_event(CommentNotification(EventType.COMMENT_DELETED, 7, 103))

    assert event == CommentDeleted(comment_id=103)


async def test_a_document_deletion_needs_no_loading(event_loader: NotificationEventLoader) -> None:
    assert await event_loader.load_event(DocumentDeletedNotification(7)) == DocumentDeleted()


async def test_a_revocation_needs_no_loading(event_loader: NotificationEventLoader) -> None:
    assert await event_loader.load_event(AccessRevokedNotification(7, 51)) == AccessRevoked(51)


async def test_a_comment_whose_document_vanished_while_loading_is_not_loaded(
    unit_of_work_factory: UnitOfWorkFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        alice = add_user(unit_of_work, "alice")
        document = add_document(unit_of_work, alice)
        comment = add_comment(unit_of_work, document, alice)
        unit_of_work.commit()

    def fail_because_the_document_is_gone(*_: object) -> None:
        raise DocumentNotFoundError("The document was deleted.")

    monkeypatch.setattr(
        CommentViewBuilder, "build_comment_views", fail_because_the_document_is_gone
    )
    event_loader = NotificationEventLoader(unit_of_work_factory, CommentViewBuilder())

    event = await event_loader.load_event(
        CommentNotification(EventType.COMMENT_CREATED, document.document_id, comment.comment_id)
    )

    assert event is None
