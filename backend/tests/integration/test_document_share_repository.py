from app.repositories.unit_of_work import UnitOfWork
from tests.integration.builders import FIXED_TIME, ONE_MINUTE, add_document, add_user


def test_added_share_can_be_found(unit_of_work: UnitOfWork) -> None:
    document = add_document(unit_of_work, add_user(unit_of_work, "alice"))
    collaborator = add_user(unit_of_work, "bob")

    share = unit_of_work.document_shares.add_share(
        document.document_id, collaborator.user_id, FIXED_TIME
    )

    assert (share.document_id, share.user_id, share.shared_at) == (
        document.document_id,
        collaborator.user_id,
        FIXED_TIME,
    )
    assert (
        unit_of_work.document_shares.find_share(document.document_id, collaborator.user_id) == share
    )


def test_find_share_distinguishes_users_and_documents(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work, "alice")
    collaborator = add_user(unit_of_work, "bob")
    shared_document = add_document(unit_of_work, owner)
    other_document = add_document(unit_of_work, owner)
    unit_of_work.document_shares.add_share(
        shared_document.document_id, collaborator.user_id, FIXED_TIME
    )
    shares = unit_of_work.document_shares

    assert shares.find_share(other_document.document_id, collaborator.user_id) is None
    assert shares.find_share(shared_document.document_id, owner.user_id) is None


def test_remove_share_reports_whether_a_share_was_removed(unit_of_work: UnitOfWork) -> None:
    document = add_document(unit_of_work, add_user(unit_of_work, "alice"))
    collaborator = add_user(unit_of_work, "bob")
    unit_of_work.document_shares.add_share(document.document_id, collaborator.user_id, FIXED_TIME)

    assert unit_of_work.document_shares.remove_share(document.document_id, collaborator.user_id)
    assert not unit_of_work.document_shares.remove_share(document.document_id, collaborator.user_id)
    assert (
        unit_of_work.document_shares.find_share(document.document_id, collaborator.user_id) is None
    )


def test_shares_are_listed_oldest_first(unit_of_work: UnitOfWork) -> None:
    document = add_document(unit_of_work, add_user(unit_of_work, "alice"))
    later_collaborator = add_user(unit_of_work, "bob")
    earlier_collaborator = add_user(unit_of_work, "carol")
    shares = unit_of_work.document_shares
    shares.add_share(document.document_id, later_collaborator.user_id, FIXED_TIME + ONE_MINUTE)
    shares.add_share(document.document_id, earlier_collaborator.user_id, FIXED_TIME)

    listed_shares = shares.list_shares_of_document(document.document_id)

    assert [share.user_id for share in listed_shares] == [
        earlier_collaborator.user_id,
        later_collaborator.user_id,
    ]


def test_listing_shares_of_a_document_without_shares_returns_an_empty_list(
    unit_of_work: UnitOfWork,
) -> None:
    document = add_document(unit_of_work, add_user(unit_of_work))

    assert unit_of_work.document_shares.list_shares_of_document(document.document_id) == []
