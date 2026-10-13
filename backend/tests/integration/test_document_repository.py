import psycopg
import pytest

from app.repositories.unit_of_work import UnitOfWork, UnitOfWorkFactory
from tests.database_helpers import to_libpq_conninfo
from tests.integration.builders import FIXED_TIME, ONE_MINUTE, add_document, add_user


def test_added_document_is_returned_with_generated_id(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work)

    document = unit_of_work.documents.add_document(owner.user_id, "notes.txt", FIXED_TIME)

    assert document.document_id > 0
    assert (document.owner_id, document.title, document.created_at) == (
        owner.user_id,
        "notes.txt",
        FIXED_TIME,
    )


def test_document_can_be_found_by_id(unit_of_work: UnitOfWork) -> None:
    document = add_document(unit_of_work, add_user(unit_of_work))

    assert unit_of_work.documents.find_document_by_id(document.document_id) == document


def test_unknown_document_id_finds_nothing(unit_of_work: UnitOfWork) -> None:
    assert unit_of_work.documents.find_document_by_id(999_999) is None
    assert unit_of_work.documents.find_document_by_id_and_lock_row(999_999) is None


def test_locking_find_returns_the_document(unit_of_work: UnitOfWork) -> None:
    document = add_document(unit_of_work, add_user(unit_of_work))

    assert unit_of_work.documents.find_document_by_id_and_lock_row(document.document_id) == document


def test_row_lock_blocks_other_transactions_until_the_holder_finishes(
    unit_of_work_factory: UnitOfWorkFactory, clean_database_url: str
) -> None:
    with unit_of_work_factory.create_unit_of_work() as setup_unit_of_work:
        document = add_document(setup_unit_of_work, add_user(setup_unit_of_work))
        setup_unit_of_work.commit()

    with unit_of_work_factory.create_unit_of_work() as lock_holder:
        lock_holder.documents.find_document_by_id_and_lock_row(document.document_id)

        with (
            psycopg.connect(to_libpq_conninfo(clean_database_url)) as other_connection,
            pytest.raises(psycopg.errors.LockNotAvailable),
        ):
            other_connection.execute(
                "SELECT 1 FROM documents WHERE document_id = %s FOR UPDATE NOWAIT",
                (document.document_id,),
            )


def test_delete_reports_whether_a_document_was_deleted(unit_of_work: UnitOfWork) -> None:
    document = add_document(unit_of_work, add_user(unit_of_work))

    assert unit_of_work.documents.delete_document(document.document_id) is True
    assert unit_of_work.documents.find_document_by_id(document.document_id) is None
    assert unit_of_work.documents.delete_document(document.document_id) is False


def test_owned_documents_are_listed_newest_first_and_exclude_other_owners(
    unit_of_work: UnitOfWork,
) -> None:
    owner = add_user(unit_of_work, "alice")
    other_user = add_user(unit_of_work, "bob")
    older = add_document(unit_of_work, owner, title="older.txt")
    newer = add_document(unit_of_work, owner, title="newer.txt", created_at=FIXED_TIME + ONE_MINUTE)
    add_document(unit_of_work, other_user, title="not-mine.txt")

    documents = unit_of_work.documents.list_documents_owned_by(owner.user_id)

    assert documents == [newer, older]


def test_documents_created_at_the_same_moment_are_ordered_by_id_descending(
    unit_of_work: UnitOfWork,
) -> None:
    owner = add_user(unit_of_work)
    first = add_document(unit_of_work, owner, title="first.txt")
    second = add_document(unit_of_work, owner, title="second.txt")

    assert unit_of_work.documents.list_documents_owned_by(owner.user_id) == [second, first]


def test_shared_documents_are_only_those_with_a_share_row_for_the_user(
    unit_of_work: UnitOfWork,
) -> None:
    owner = add_user(unit_of_work, "alice")
    collaborator = add_user(unit_of_work, "bob")
    older = add_document(unit_of_work, owner, title="older.txt")
    newer = add_document(unit_of_work, owner, title="newer.txt", created_at=FIXED_TIME + ONE_MINUTE)
    add_document(unit_of_work, owner, title="private.txt")
    unit_of_work.document_shares.add_share(older.document_id, collaborator.user_id, FIXED_TIME)
    unit_of_work.document_shares.add_share(newer.document_id, collaborator.user_id, FIXED_TIME)

    assert unit_of_work.documents.list_documents_shared_with(collaborator.user_id) == [newer, older]
    assert unit_of_work.documents.list_documents_shared_with(owner.user_id) == []
