"""Which events each service operation publishes. The fake unit of work hands events to the
`InMemoryEventBroadcaster` only when it commits, so these tests also show that an operation that
fails publishes nothing."""

from datetime import UTC, datetime

import pytest

from app.domain.authenticated_user import AuthenticatedUser
from app.domain.comment_view import CommentView
from app.domain.exceptions import (
    InvalidCommentBodyError,
    PermissionDeniedError,
)
from app.server_events.events import (
    AccessRevoked,
    CommentCreated,
    CommentDeleted,
    CommentUpdated,
    DocumentDeleted,
    DocumentEvent,
)
from tests.fakes.fake_clock import FakeClock
from tests.fakes.in_memory_persistence import FakeCommentRepository, FakeDocumentShareRepository
from tests.unit.document_test_setup import DocumentTestSetup, build_document_test_setup

NOON = datetime(2026, 10, 5, 12, 0, tzinfo=UTC)


def build_setup() -> DocumentTestSetup:
    return build_document_test_setup(FakeClock(NOON), max_document_lines=1000, max_line_length=500)


def set_up_shared_document(
    setup: DocumentTestSetup,
) -> tuple[AuthenticatedUser, AuthenticatedUser, int]:
    """Alice owns a document with the content "Hello, world!", shared with bob."""
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)
    setup.add_share(document_id, bob, NOON)
    return alice, bob, document_id


def post_comment(
    setup: DocumentTestSetup, author: AuthenticatedUser, document_id: int, body: str
) -> CommentView:
    return setup.comment_service.create_comment(author, document_id, 7, 12, "world", body)


def delivered_events(setup: DocumentTestSetup) -> list[tuple[int, DocumentEvent]]:
    return setup.database.event_broadcaster.delivered_events


# --- comments ---


def test_creating_a_comment_publishes_comment_created_with_the_full_comment() -> None:
    setup = build_setup()
    _, bob, document_id = set_up_shared_document(setup)

    comment = post_comment(setup, bob, document_id, "Which world?")

    assert delivered_events(setup) == [(document_id, CommentCreated(comment))]


def test_editing_a_comment_publishes_comment_updated_with_the_edited_comment() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup)
    original = post_comment(setup, bob, document_id, "Which world?")
    setup.database.event_broadcaster.delivered_events.clear()

    edited = setup.comment_service.edit_comment(alice, document_id, original.comment_id, "Which?")

    assert edited.body == "Which?"
    assert delivered_events(setup) == [(document_id, CommentUpdated(edited))]


def test_deleting_a_comment_publishes_comment_deleted_with_its_id() -> None:
    setup = build_setup()
    _, bob, document_id = set_up_shared_document(setup)
    comment = post_comment(setup, bob, document_id, "Which world?")
    setup.database.event_broadcaster.delivered_events.clear()

    setup.comment_service.delete_comment(bob, document_id, comment.comment_id)

    assert delivered_events(setup) == [(document_id, CommentDeleted(comment.comment_id))]


def test_deleting_a_comment_that_another_request_already_deleted_publishes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = build_setup()
    _, bob, document_id = set_up_shared_document(setup)
    comment = post_comment(setup, bob, document_id, "Which world?")
    setup.database.event_broadcaster.delivered_events.clear()
    # The comment is gone by the time this request deletes it, so this request deleted nothing.
    monkeypatch.setattr(FakeCommentRepository, "delete_comment", lambda *_: False)

    setup.comment_service.delete_comment(bob, document_id, comment.comment_id)

    assert delivered_events(setup) == []


def test_a_rejected_comment_publishes_nothing() -> None:
    setup = build_setup()
    _, bob, document_id = set_up_shared_document(setup)

    with pytest.raises(InvalidCommentBodyError):
        post_comment(setup, bob, document_id, "   ")

    assert delivered_events(setup) == []


def test_a_rejected_edit_publishes_nothing() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup)
    comment = post_comment(setup, alice, document_id, "Which world?")
    setup.database.event_broadcaster.delivered_events.clear()

    with pytest.raises(PermissionDeniedError):
        setup.comment_service.edit_comment(bob, document_id, comment.comment_id, "Hijacked")

    assert delivered_events(setup) == []


def test_a_rejected_deletion_publishes_nothing() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup)
    comment = post_comment(setup, alice, document_id, "Which world?")
    setup.database.event_broadcaster.delivered_events.clear()

    with pytest.raises(PermissionDeniedError):
        setup.comment_service.delete_comment(bob, document_id, comment.comment_id)

    assert delivered_events(setup) == []


def test_listing_comments_publishes_nothing() -> None:
    setup = build_setup()
    _, bob, document_id = set_up_shared_document(setup)
    post_comment(setup, bob, document_id, "Which world?")
    setup.database.event_broadcaster.delivered_events.clear()

    setup.comment_service.list_comments_of_document(bob, document_id)

    assert delivered_events(setup) == []


# --- documents and access ---


def test_deleting_a_document_publishes_document_deleted() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup)

    setup.document_service.delete_document(alice, document_id)

    assert delivered_events(setup) == [(document_id, DocumentDeleted())]


def test_a_collaborator_who_fails_to_delete_a_document_publishes_nothing() -> None:
    setup = build_setup()
    _, bob, document_id = set_up_shared_document(setup)

    with pytest.raises(PermissionDeniedError):
        setup.document_service.delete_document(bob, document_id)

    assert delivered_events(setup) == []


def test_revoking_access_publishes_access_revoked_for_that_user() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup)

    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    assert delivered_events(setup) == [(document_id, AccessRevoked(bob.user_id))]


def test_revoking_access_nobody_has_publishes_nothing() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup)
    stranger = setup.add_user("carol")

    setup.sharing_service.revoke_access_of_user(alice, document_id, stranger.user_id)

    assert delivered_events(setup) == []


def test_revoking_access_that_another_request_already_revoked_publishes_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup)
    monkeypatch.setattr(FakeDocumentShareRepository, "remove_share", lambda *_: False)

    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    assert delivered_events(setup) == []


def test_a_collaborator_who_fails_to_revoke_access_publishes_nothing() -> None:
    setup = build_setup()
    _, bob, document_id = set_up_shared_document(setup)

    with pytest.raises(PermissionDeniedError):
        setup.sharing_service.revoke_access_of_user(bob, document_id, bob.user_id)

    assert delivered_events(setup) == []


def test_sharing_a_document_publishes_nothing() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup)
    setup.add_user("carol")

    setup.sharing_service.share_document_with_user(alice, document_id, "carol")

    assert delivered_events(setup) == []


# --- subscribers receive what was published ---


@pytest.mark.anyio
async def test_a_subscriber_of_the_document_receives_the_events_in_order() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup)
    subscription = await setup.database.event_broadcaster.subscribe(document_id, alice.user_id)

    comment = post_comment(setup, bob, document_id, "Which world?")
    setup.comment_service.delete_comment(bob, document_id, comment.comment_id)

    assert await subscription.wait_for_next_event(0) == CommentCreated(comment)
    assert await subscription.wait_for_next_event(0) == CommentDeleted(comment.comment_id)
    assert await subscription.wait_for_next_event(0) is None


@pytest.mark.anyio
async def test_a_subscriber_of_another_document_receives_nothing() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup)
    other_document_id = setup.add_document(alice, "other.txt", "Other text", NOON)
    subscription = await setup.database.event_broadcaster.subscribe(
        other_document_id, alice.user_id
    )

    post_comment(setup, bob, document_id, "Which world?")

    assert await subscription.wait_for_next_event(0) is None
