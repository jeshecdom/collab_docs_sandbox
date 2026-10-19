from datetime import UTC, datetime, timedelta

import pytest

from app.domain.document_permissions import DocumentPermissions
from app.domain.exceptions import (
    DocumentNotFoundError,
    EmptyFileError,
    PermissionDeniedError,
    UserNotFoundError,
)
from tests.fakes.fake_clock import FakeClock
from tests.unit.document_test_setup import DocumentTestSetup, build_document_test_setup

NOON = datetime(2026, 10, 5, 12, 0, tzinfo=UTC)
ONE_HOUR = timedelta(hours=1)
NOT_AN_EXISTING_DOCUMENT_ID = 9999


def build_setup() -> DocumentTestSetup:
    return build_document_test_setup(FakeClock(NOON), max_document_lines=1000, max_line_length=500)


# --- upload (FR-D1, FR-D3) ---


def test_uploading_a_file_creates_a_document_owned_by_the_uploader() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")

    summary = setup.document_service.upload_document(alice, "meeting-notes.txt", b"Hello")

    assert summary.title == "meeting-notes.txt"
    assert summary.owner.user_id == alice.user_id
    assert summary.owner.username == "alice"
    assert summary.created_at == NOON
    assert summary.comment_count == 0


def test_uploaded_text_is_stored_with_normalized_line_endings() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    summary = setup.document_service.upload_document(alice, "notes.txt", b"one\r\ntwo\rthree")

    content = setup.document_service.get_document_content(alice, summary.document_id)

    assert content == "one\ntwo\nthree"


def test_a_rejected_upload_stores_nothing() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")

    with pytest.raises(EmptyFileError):
        setup.document_service.upload_document(alice, "notes.txt", b"")

    lists = setup.document_service.list_documents_of_user(alice)
    assert lists.owned_documents == []


# --- listing (FR-D4) ---


def test_a_user_without_documents_gets_two_empty_lists() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")

    lists = setup.document_service.list_documents_of_user(alice)

    assert lists.owned_documents == []
    assert lists.shared_documents == []


def test_owned_documents_are_listed_newest_first_with_their_owner() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    older_id = setup.add_document(alice, "older.txt", "text", NOON)
    newer_id = setup.add_document(alice, "newer.txt", "text", NOON + ONE_HOUR)

    lists = setup.document_service.list_documents_of_user(alice)

    assert [summary.document_id for summary in lists.owned_documents] == [newer_id, older_id]
    assert [summary.title for summary in lists.owned_documents] == ["newer.txt", "older.txt"]
    assert {summary.owner.username for summary in lists.owned_documents} == {"alice"}
    assert lists.shared_documents == []


def test_shared_documents_are_listed_separately_with_their_own_owner() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "from-alice.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)

    lists = setup.document_service.list_documents_of_user(bob)

    assert lists.owned_documents == []
    assert len(lists.shared_documents) == 1
    shared = lists.shared_documents[0]
    assert (shared.document_id, shared.title) == (document_id, "from-alice.txt")
    assert (shared.owner.user_id, shared.owner.username) == (alice.user_id, "alice")


def test_documents_of_other_users_that_are_not_shared_are_not_listed() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    setup.add_document(alice, "private.txt", "text", NOON)

    lists = setup.document_service.list_documents_of_user(bob)

    assert lists.owned_documents == []
    assert lists.shared_documents == []


def test_each_listed_document_shows_how_many_comments_it_has() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    commented_id = setup.add_document(alice, "commented.txt", "text", NOON)
    uncommented_id = setup.add_document(alice, "uncommented.txt", "text", NOON + ONE_HOUR)
    shared_id = setup.add_document(bob, "shared.txt", "text", NOON)
    setup.add_share(shared_id, alice, NOON)
    for author in (alice, alice, bob):
        setup.add_comment(commented_id, author)
    setup.add_comment(shared_id, bob)

    lists = setup.document_service.list_documents_of_user(alice)

    owned_counts = {summary.document_id: summary.comment_count for summary in lists.owned_documents}
    assert owned_counts == {commented_id: 3, uncommented_id: 0}
    assert [summary.comment_count for summary in lists.shared_documents] == [1]


# --- viewing (FR-D5, access rules) ---


def test_the_owner_sees_the_document_with_all_permissions() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    detail = setup.document_service.get_document_detail(alice, document_id)

    assert detail.summary.document_id == document_id
    assert detail.summary.owner.username == "alice"
    assert detail.my_permissions == DocumentPermissions(
        can_share=True, can_delete_document=True, can_moderate_comments=True
    )


def test_a_collaborator_sees_the_document_without_owner_permissions() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)

    detail = setup.document_service.get_document_detail(bob, document_id)

    assert detail.summary.owner.username == "alice"
    assert detail.my_permissions == DocumentPermissions(
        can_share=False, can_delete_document=False, can_moderate_comments=False
    )


def test_the_detail_shows_the_comment_count() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_comment(document_id, alice)
    setup.add_comment(document_id, alice)

    detail = setup.document_service.get_document_detail(alice, document_id)

    assert detail.summary.comment_count == 2


def test_a_viewer_reads_the_content_exactly_as_stored() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(
        alice, "notes.txt", "  Line one\n\tLine two \U0001f600\n", NOON
    )
    setup.add_share(document_id, bob, NOON)

    assert setup.document_service.get_document_content(alice, document_id) == (
        "  Line one\n\tLine two \U0001f600\n"
    )
    assert setup.document_service.get_document_content(bob, document_id) == (
        "  Line one\n\tLine two \U0001f600\n"
    )


def test_a_user_without_access_is_told_the_document_does_not_exist() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "private.txt", "text", NOON)

    with pytest.raises(DocumentNotFoundError) as detail_error:
        setup.document_service.get_document_detail(carol, document_id)
    with pytest.raises(DocumentNotFoundError):
        setup.document_service.get_document_content(carol, document_id)

    assert detail_error.value.error_code == "document_not_found"


def test_a_document_that_does_not_exist_and_one_without_access_look_the_same() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "private.txt", "text", NOON)

    with pytest.raises(DocumentNotFoundError) as without_access:
        setup.document_service.get_document_detail(carol, document_id)
    with pytest.raises(DocumentNotFoundError) as nonexistent:
        setup.document_service.get_document_detail(carol, NOT_AN_EXISTING_DOCUMENT_ID)

    assert without_access.value.message == nonexistent.value.message


# --- deleting (FR-D6) ---


def test_the_owner_deletes_the_document_with_its_content_shares_and_comments() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)
    setup.add_comment(document_id, bob)

    setup.document_service.delete_document(alice, document_id)

    assert not setup.has_document(document_id)
    tables = setup.database.tables
    assert document_id not in tables.document_contents
    assert tables.document_shares == {}
    assert tables.comments == {}
    assert setup.document_service.list_documents_of_user(bob).shared_documents == []


def test_a_collaborator_cannot_delete_the_document() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)

    with pytest.raises(PermissionDeniedError) as raised:
        setup.document_service.delete_document(bob, document_id)

    assert raised.value.error_code == "not_allowed"
    assert setup.has_document(document_id)


def test_a_user_without_access_cannot_delete_and_is_told_it_does_not_exist() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)

    with pytest.raises(DocumentNotFoundError):
        setup.document_service.delete_document(carol, document_id)

    assert setup.has_document(document_id)


def test_deleting_a_document_that_does_not_exist_is_reported_as_not_found() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")

    with pytest.raises(DocumentNotFoundError):
        setup.document_service.delete_document(alice, NOT_AN_EXISTING_DOCUMENT_ID)


# --- an owner who disappears while the summary is built ---


def test_a_document_whose_owner_no_longer_exists_is_reported_as_a_missing_user() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "text", NOON)
    setup.add_share(document_id, bob, NOON)
    setup.remove_user(alice)

    with pytest.raises(UserNotFoundError) as detail_error:
        setup.document_service.get_document_detail(bob, document_id)
    with pytest.raises(UserNotFoundError):
        setup.document_service.list_documents_of_user(bob)

    assert detail_error.value.error_code == "user_not_found"


def test_the_error_for_several_vanished_owners_lists_all_of_them_in_order() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    carol = setup.add_user("carol")
    for owner, title in ((bob, "from-bob.txt"), (alice, "from-alice.txt")):
        document_id = setup.add_document(owner, title, "text", NOON)
        setup.add_share(document_id, carol, NOON)
    setup.remove_user(bob)
    setup.remove_user(alice)

    with pytest.raises(UserNotFoundError) as raised:
        setup.document_service.list_documents_of_user(carol)

    assert raised.value.details == {"user_ids": [alice.user_id, bob.user_id]}
    assert str(alice.user_id) in raised.value.message
    assert str(bob.user_id) in raised.value.message
