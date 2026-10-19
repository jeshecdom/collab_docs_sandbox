"""An id outside the range the database stores behaves like an id that does not exist,
instead of making PostgreSQL fail with a numeric overflow."""

import pytest

from app.repositories.unit_of_work import UnitOfWork
from tests.integration.builders import add_comment, add_document, add_user

IMPOSSIBLE_IDENTIFIERS = [0, -1, 2**63, 2**70]


@pytest.fixture(params=IMPOSSIBLE_IDENTIFIERS)
def impossible_id(request: pytest.FixtureRequest) -> int:
    return int(request.param)


def test_a_user_with_an_impossible_id_is_not_found(
    unit_of_work: UnitOfWork, impossible_id: int
) -> None:
    assert unit_of_work.users.find_user_by_id(impossible_id) is None


def test_documents_with_an_impossible_id_are_not_found_or_deleted(
    unit_of_work: UnitOfWork, impossible_id: int
) -> None:
    assert unit_of_work.documents.find_document_by_id(impossible_id) is None
    assert unit_of_work.documents.find_document_by_id_and_lock_row(impossible_id) is None
    assert unit_of_work.documents.delete_document(impossible_id) is False
    assert unit_of_work.document_contents.find_content(impossible_id) is None


def test_listing_documents_of_an_impossible_user_id_gives_nothing(
    unit_of_work: UnitOfWork, impossible_id: int
) -> None:
    assert unit_of_work.documents.list_documents_owned_by(impossible_id) == []
    assert unit_of_work.documents.list_documents_shared_with(impossible_id) == []


def test_shares_with_an_impossible_id_are_not_found_or_removed(
    unit_of_work: UnitOfWork, impossible_id: int
) -> None:
    owner = add_user(unit_of_work, "alice")
    document = add_document(unit_of_work, owner)

    assert unit_of_work.document_shares.list_shares_of_document(impossible_id) == []
    assert unit_of_work.document_shares.find_share(impossible_id, owner.user_id) is None
    assert unit_of_work.document_shares.find_share(document.document_id, impossible_id) is None
    assert unit_of_work.document_shares.remove_share(impossible_id, owner.user_id) is False
    assert unit_of_work.document_shares.remove_share(document.document_id, impossible_id) is False


def test_participants_with_an_impossible_id_are_not_found(
    unit_of_work: UnitOfWork, impossible_id: int
) -> None:
    owner = add_user(unit_of_work, "alice")
    document = add_document(unit_of_work, owner)

    participants = unit_of_work.document_participants
    assert participants.find_highest_participant_number(impossible_id) is None
    assert participants.find_participant(impossible_id, owner.user_id) is None
    assert participants.find_participant(document.document_id, impossible_id) is None


def test_comments_with_an_impossible_id_are_not_found_changed_or_deleted(
    unit_of_work: UnitOfWork, impossible_id: int
) -> None:
    owner = add_user(unit_of_work, "alice")
    document = add_document(unit_of_work, owner)
    comment = add_comment(unit_of_work, document, owner)
    comments = unit_of_work.comments

    assert comments.find_comment_by_id(impossible_id) is None
    assert comments.list_comments_of_document(impossible_id) == []
    assert (
        comments.update_comment_body(impossible_id, "new", comment.created_at, owner.user_id)
        is None
    )
    assert comments.delete_comment(impossible_id) is False


def test_impossible_ids_are_ignored_when_counting_comments(
    unit_of_work: UnitOfWork, impossible_id: int
) -> None:
    owner = add_user(unit_of_work, "alice")
    document = add_document(unit_of_work, owner)
    add_comment(unit_of_work, document, owner)

    counts = unit_of_work.comments.count_comments_by_document([impossible_id, document.document_id])

    assert counts == {document.document_id: 1}
    assert unit_of_work.comments.count_comments_by_document([impossible_id]) == {}
