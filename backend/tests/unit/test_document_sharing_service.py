from datetime import UTC, datetime, timedelta

import pytest

from app.domain.constraint_names import (
    DOCUMENT_SHARES_DOCUMENT_FOREIGN_KEY,
    DOCUMENT_SHARES_USER_FOREIGN_KEY,
)
from app.domain.document_share import DocumentShare
from app.domain.exceptions import (
    AlreadySharedError,
    CannotShareWithOwnerError,
    DatabaseConstraintViolationError,
    DocumentNotFoundError,
    PermissionDeniedError,
    UnknownUsernameError,
    UserNotFoundError,
)
from tests.fakes.fake_clock import FakeClock
from tests.fakes.in_memory_persistence import FakeDocumentShareRepository
from tests.unit.document_test_setup import DocumentTestSetup, build_document_test_setup

NOON = datetime(2026, 10, 5, 12, 0, tzinfo=UTC)
ONE_HOUR = timedelta(hours=1)
NOT_AN_EXISTING_DOCUMENT_ID = 9999
NOT_AN_EXISTING_USER_ID = 8888


def build_setup() -> DocumentTestSetup:
    return build_document_test_setup(FakeClock(NOON), max_document_lines=1000, max_line_length=500)


# --- sharing (FR-S1) ---


def test_the_owner_shares_a_document_with_a_user() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    share = setup.sharing_service.share_document_with_user(alice, document_id, "bob")

    assert (share.user.user_id, share.user.username) == (bob.user_id, "bob")
    assert share.shared_at == NOON
    assert setup.document_service.get_document_content(bob, document_id) == "text"


def test_the_username_is_matched_ignoring_letter_case_and_shown_as_stored() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    setup.add_user("Bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    share = setup.sharing_service.share_document_with_user(alice, document_id, "bOB")

    assert share.user.username == "Bob"


@pytest.mark.parametrize(
    "unknown_username",
    ["nobody", "", "has space", "bob\x00", "bob\n", "A" * 21],
)
def test_sharing_with_a_username_nobody_has_is_rejected(unknown_username: str) -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    with pytest.raises(UnknownUsernameError) as raised:
        setup.sharing_service.share_document_with_user(alice, document_id, unknown_username)

    assert raised.value.error_code == "unknown_username"


@pytest.mark.parametrize("owner_username_as_typed", ["alice", "ALICE"])
def test_sharing_a_document_with_its_owner_is_rejected(owner_username_as_typed: str) -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    with pytest.raises(CannotShareWithOwnerError) as raised:
        setup.sharing_service.share_document_with_user(alice, document_id, owner_username_as_typed)

    assert raised.value.error_code == "cannot_share_with_owner"
    assert setup.sharing_service.list_shares_of_document(alice, document_id) == []


def test_sharing_twice_with_the_same_user_is_rejected_and_keeps_the_first_share() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.sharing_service.share_document_with_user(alice, document_id, "bob")
    setup.clock.advance(ONE_HOUR)

    with pytest.raises(AlreadySharedError) as raised:
        setup.sharing_service.share_document_with_user(alice, document_id, "bob")

    assert raised.value.error_code == "already_shared"
    shares = setup.sharing_service.list_shares_of_document(alice, document_id)
    assert [(share.user.user_id, share.shared_at) for share in shares] == [(bob.user_id, NOON)]


def test_two_requests_sharing_with_the_same_user_at_once_leave_one_share_and_one_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The second request passes the 'already shared' check before the first one inserts."""
    setup = build_setup()
    alice = setup.add_user("alice")
    setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.sharing_service.share_document_with_user(alice, document_id, "bob")
    monkeypatch.setattr(FakeDocumentShareRepository, "find_share", lambda *_: None)

    with pytest.raises(AlreadySharedError):
        setup.sharing_service.share_document_with_user(alice, document_id, "bob")


def test_a_document_deleted_while_being_shared_is_reported_as_not_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    def fail_as_if_the_document_vanished(*_: object) -> DocumentShare:
        raise DatabaseConstraintViolationError("gone", DOCUMENT_SHARES_DOCUMENT_FOREIGN_KEY)

    monkeypatch.setattr(FakeDocumentShareRepository, "add_share", fail_as_if_the_document_vanished)

    with pytest.raises(DocumentNotFoundError):
        setup.sharing_service.share_document_with_user(alice, document_id, "bob")


def test_a_user_deleted_while_being_shared_with_is_reported_as_a_missing_user(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    def fail_as_if_the_user_vanished(*_: object) -> DocumentShare:
        raise DatabaseConstraintViolationError("gone", DOCUMENT_SHARES_USER_FOREIGN_KEY)

    monkeypatch.setattr(FakeDocumentShareRepository, "add_share", fail_as_if_the_user_vanished)

    with pytest.raises(UserNotFoundError) as raised:
        setup.sharing_service.share_document_with_user(alice, document_id, "bob")

    assert raised.value.error_code == "user_not_found"


def test_an_unexpected_constraint_violation_is_not_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    def fail_with_another_constraint(*_: object) -> DocumentShare:
        raise DatabaseConstraintViolationError("other", "some-other-constraint")

    monkeypatch.setattr(FakeDocumentShareRepository, "add_share", fail_with_another_constraint)

    with pytest.raises(DatabaseConstraintViolationError):
        setup.sharing_service.share_document_with_user(alice, document_id, "bob")


def test_only_the_owner_can_share() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)

    with pytest.raises(PermissionDeniedError) as raised:
        setup.sharing_service.share_document_with_user(bob, document_id, "carol")

    assert raised.value.error_code == "not_allowed"
    assert setup.sharing_service.list_shares_of_document(alice, document_id)[0].user.username == (
        "bob"
    )


def test_sharing_a_document_one_cannot_see_is_reported_as_not_found() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    carol = setup.add_user("carol")
    setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    with pytest.raises(DocumentNotFoundError):
        setup.sharing_service.share_document_with_user(carol, document_id, "bob")


def test_a_username_is_not_looked_up_for_a_user_without_access() -> None:
    """Otherwise a stranger could learn which usernames exist from the error."""
    setup = build_setup()
    alice = setup.add_user("alice")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    with pytest.raises(DocumentNotFoundError):
        setup.sharing_service.share_document_with_user(carol, document_id, "no-such-user")


# --- listing shares (FR-S2) ---


def test_the_owner_sees_every_collaborator_with_the_date_access_was_granted() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_user("bob")
    setup.add_user("carol")
    setup.sharing_service.share_document_with_user(alice, document_id, "bob")
    setup.clock.advance(ONE_HOUR)
    setup.sharing_service.share_document_with_user(alice, document_id, "carol")

    shares = setup.sharing_service.list_shares_of_document(alice, document_id)

    assert [(share.user.username, share.shared_at) for share in shares] == [
        ("bob", NOON),
        ("carol", NOON + ONE_HOUR),
    ]


def test_a_document_that_is_not_shared_has_no_shares() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    assert setup.sharing_service.list_shares_of_document(alice, document_id) == []


def test_listing_shares_of_a_collaborator_who_no_longer_exists_reports_a_missing_user() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)
    setup.remove_user(bob)

    with pytest.raises(UserNotFoundError):
        setup.sharing_service.list_shares_of_document(alice, document_id)


def test_a_collaborator_cannot_list_the_shares() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)

    with pytest.raises(PermissionDeniedError):
        setup.sharing_service.list_shares_of_document(bob, document_id)


def test_a_user_without_access_cannot_list_the_shares_and_is_told_it_does_not_exist() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    with pytest.raises(DocumentNotFoundError):
        setup.sharing_service.list_shares_of_document(carol, document_id)


# --- revoking (FR-S3) ---


def test_revoking_access_removes_the_document_from_the_collaborator() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)

    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    assert setup.sharing_service.list_shares_of_document(alice, document_id) == []
    assert setup.document_service.list_documents_of_user(bob).shared_documents == []
    with pytest.raises(DocumentNotFoundError):
        setup.document_service.get_document_content(bob, document_id)


def test_revoking_access_keeps_the_comments_of_the_collaborator() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)
    setup.add_comment(document_id, bob)

    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    assert setup.document_service.get_document_detail(alice, document_id).summary.comment_count == 1


def test_revoking_one_collaborator_keeps_the_others() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)
    setup.add_share(document_id, carol, NOON)

    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    remaining = setup.sharing_service.list_shares_of_document(alice, document_id)
    assert [share.user.username for share in remaining] == ["carol"]


def test_the_document_can_be_shared_again_after_revoking() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)
    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    setup.sharing_service.share_document_with_user(alice, document_id, "bob")

    assert setup.document_service.get_document_content(bob, document_id) == "text"


def test_revoking_access_nobody_has_succeeds_without_changing_anything() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)

    setup.sharing_service.revoke_access_of_user(alice, document_id, NOT_AN_EXISTING_USER_ID)

    shares = setup.sharing_service.list_shares_of_document(alice, document_id)
    assert [share.user.username for share in shares] == ["bob"]


def test_a_collaborator_cannot_revoke_access() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)
    setup.add_share(document_id, carol, NOON)

    with pytest.raises(PermissionDeniedError):
        setup.sharing_service.revoke_access_of_user(bob, document_id, carol.user_id)

    assert len(setup.sharing_service.list_shares_of_document(alice, document_id)) == 2


def test_a_collaborator_cannot_revoke_their_own_access_either() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)

    with pytest.raises(PermissionDeniedError):
        setup.sharing_service.revoke_access_of_user(bob, document_id, bob.user_id)

    assert setup.document_service.get_document_content(bob, document_id) == "text"


def test_revoking_on_a_document_one_cannot_see_is_reported_as_not_found() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    with pytest.raises(DocumentNotFoundError):
        setup.sharing_service.revoke_access_of_user(carol, document_id, carol.user_id)

    with pytest.raises(DocumentNotFoundError):
        setup.sharing_service.revoke_access_of_user(alice, NOT_AN_EXISTING_DOCUMENT_ID, 1)
