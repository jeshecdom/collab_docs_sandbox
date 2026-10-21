from datetime import UTC, datetime

import pytest

from app.domain.exceptions import DocumentNotFoundError
from app.server_events.events import AccessRevoked, CommentCreated, DocumentDeleted
from app.services.document_access_policy import DocumentAccessPolicy
from app.services.document_event_service import DocumentEventService
from tests.fakes.fake_clock import FakeClock
from tests.unit.document_test_setup import DocumentTestSetup, build_document_test_setup

NOON = datetime(2026, 10, 5, 12, 0, tzinfo=UTC)
NOT_AN_EXISTING_DOCUMENT_ID = 9999
NO_WAIT = 0


def build_setup() -> tuple[DocumentTestSetup, DocumentEventService]:
    setup = build_document_test_setup(FakeClock(NOON), max_document_lines=1000, max_line_length=500)
    event_service = DocumentEventService(
        unit_of_work_factory=setup.database,
        access_policy=DocumentAccessPolicy(),
        event_broadcaster=setup.database.event_broadcaster,
    )
    return setup, event_service


def test_the_owner_receives_the_events_of_the_document() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)
    setup.add_share(document_id, bob, NOON)
    subscription = event_service.subscribe_to_events_of_document(alice, document_id)

    comment = setup.comment_service.create_comment(bob, document_id, 7, 12, "world", "Which?")

    assert subscription.wait_for_next_event(NO_WAIT) == CommentCreated(comment)


def test_a_collaborator_receives_the_events_of_the_document() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)
    setup.add_share(document_id, bob, NOON)
    subscription = event_service.subscribe_to_events_of_document(bob, document_id)

    setup.document_service.delete_document(alice, document_id)

    assert subscription.wait_for_next_event(NO_WAIT) == DocumentDeleted()


def test_a_user_without_access_is_told_the_document_does_not_exist() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)

    with pytest.raises(DocumentNotFoundError):
        event_service.subscribe_to_events_of_document(carol, document_id)


def test_a_document_that_does_not_exist_is_reported_as_not_found() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")

    with pytest.raises(DocumentNotFoundError):
        event_service.subscribe_to_events_of_document(alice, NOT_AN_EXISTING_DOCUMENT_ID)


def test_a_refused_user_is_not_left_subscribed() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)

    with pytest.raises(DocumentNotFoundError):
        event_service.subscribe_to_events_of_document(carol, document_id)

    assert setup.database.event_broadcaster.count_open_subscriptions() == 0


def test_only_the_revoked_collaborator_hears_about_the_revocation() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)
    setup.add_share(document_id, bob, NOON)
    setup.add_share(document_id, carol, NOON)
    owner_stream = event_service.subscribe_to_events_of_document(alice, document_id)
    bob_stream = event_service.subscribe_to_events_of_document(bob, document_id)
    carol_stream = event_service.subscribe_to_events_of_document(carol, document_id)

    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    assert bob_stream.wait_for_next_event(NO_WAIT) == AccessRevoked(bob.user_id)
    assert owner_stream.wait_for_next_event(NO_WAIT) is None
    assert carol_stream.wait_for_next_event(NO_WAIT) is None


def test_a_revoked_collaborator_can_no_longer_open_a_stream() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)
    setup.add_share(document_id, bob, NOON)
    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    with pytest.raises(DocumentNotFoundError):
        event_service.subscribe_to_events_of_document(bob, document_id)
