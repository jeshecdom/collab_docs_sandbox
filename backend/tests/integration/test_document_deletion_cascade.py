from app.repositories.unit_of_work import UnitOfWork
from tests.integration.builders import FIXED_TIME, add_comment, add_document, add_user


def test_deleting_a_document_removes_its_content_shares_participants_and_comments(
    unit_of_work: UnitOfWork,
) -> None:
    owner = add_user(unit_of_work, "alice")
    collaborator = add_user(unit_of_work, "bob")
    document = add_document(unit_of_work, owner)
    unit_of_work.document_shares.add_share(document.document_id, collaborator.user_id, FIXED_TIME)
    owner_comment = add_comment(unit_of_work, document, owner)
    collaborator_comment = add_comment(unit_of_work, document, collaborator)

    unit_of_work.documents.delete_document(document.document_id)

    assert unit_of_work.document_contents.find_content(document.document_id) is None
    assert unit_of_work.document_shares.list_shares_of_document(document.document_id) == []
    assert (
        unit_of_work.document_participants.find_participant(document.document_id, owner.user_id)
        is None
    )
    assert (
        unit_of_work.document_participants.find_participant(
            document.document_id, collaborator.user_id
        )
        is None
    )
    assert unit_of_work.comments.list_comments_of_document(document.document_id) == []
    # Other users' comments go too, not only the owner's (FR-D6).
    assert unit_of_work.comments.find_comment_by_id(owner_comment.comment_id) is None
    assert unit_of_work.comments.find_comment_by_id(collaborator_comment.comment_id) is None


def test_deleting_a_document_leaves_users_and_other_documents_untouched(
    unit_of_work: UnitOfWork,
) -> None:
    owner = add_user(unit_of_work, "alice")
    deleted_document = add_document(unit_of_work, owner, title="deleted.txt")
    kept_document = add_document(unit_of_work, owner, title="kept.txt")
    kept_comment = add_comment(unit_of_work, kept_document, owner)

    unit_of_work.documents.delete_document(deleted_document.document_id)

    assert unit_of_work.users.find_user_by_id(owner.user_id) == owner
    assert unit_of_work.documents.find_document_by_id(kept_document.document_id) == kept_document
    assert unit_of_work.comments.find_comment_by_id(kept_comment.comment_id) == kept_comment
