from app.repositories.unit_of_work import UnitOfWork
from tests.integration.builders import FIXED_TIME, ONE_MINUTE, add_comment, add_document, add_user


def test_added_comment_mirrors_the_row_that_was_inserted(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work, "alice")
    commenter = add_user(unit_of_work, "bob")
    document = add_document(unit_of_work, owner)

    comment = add_comment(
        unit_of_work,
        document,
        commenter,
        body="Looks good",
        start_offset=7,
        end_offset=12,
        selected_text="world",
        created_at=FIXED_TIME,
    )

    assert comment.comment_id > 0
    assert (comment.document_id, comment.author_id) == (document.document_id, commenter.user_id)
    assert (comment.start_offset, comment.end_offset, comment.selected_text) == (7, 12, "world")
    assert (comment.body, comment.created_at) == ("Looks good", FIXED_TIME)
    assert comment.last_edited_at is None
    assert comment.last_edited_by is None


def test_selected_text_and_body_with_emoji_round_trip(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work)
    document = add_document(unit_of_work, owner, content="a\U0001f600b")

    comment = add_comment(
        unit_of_work,
        document,
        owner,
        body="Nice \U0001f600",
        start_offset=1,
        end_offset=2,
        selected_text="\U0001f600",
    )

    found_comment = unit_of_work.comments.find_comment_by_id(comment.comment_id)
    assert found_comment is not None
    assert (found_comment.selected_text, found_comment.body) == ("\U0001f600", "Nice \U0001f600")


def test_comment_can_be_found_by_id(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work)
    comment = add_comment(unit_of_work, add_document(unit_of_work, owner), owner)

    assert unit_of_work.comments.find_comment_by_id(comment.comment_id) == comment


def test_unknown_comment_id_finds_nothing(unit_of_work: UnitOfWork) -> None:
    assert unit_of_work.comments.find_comment_by_id(999_999) is None


def test_comments_of_a_document_are_listed_oldest_first_and_only_for_that_document(
    unit_of_work: UnitOfWork,
) -> None:
    owner = add_user(unit_of_work)
    document = add_document(unit_of_work, owner)
    other_document = add_document(unit_of_work, owner)
    newer = add_comment(
        unit_of_work, document, owner, body="newer", created_at=FIXED_TIME + ONE_MINUTE
    )
    older = add_comment(unit_of_work, document, owner, body="older", created_at=FIXED_TIME)
    add_comment(unit_of_work, other_document, owner, body="elsewhere")

    comments = unit_of_work.comments.list_comments_of_document(document.document_id)

    assert comments == [older, newer]


def test_updating_the_body_records_when_and_by_whom(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work, "alice")
    commenter = add_user(unit_of_work, "bob")
    document = add_document(unit_of_work, owner)
    comment = add_comment(
        unit_of_work,
        document,
        commenter,
        body="before",
        start_offset=0,
        end_offset=5,
        created_at=FIXED_TIME,
    )

    updated_comment = unit_of_work.comments.update_comment_body(
        comment.comment_id, "after", FIXED_TIME + ONE_MINUTE, owner.user_id
    )

    assert updated_comment is not None
    assert updated_comment.body == "after"
    assert updated_comment.last_edited_at == FIXED_TIME + ONE_MINUTE
    assert updated_comment.last_edited_by == owner.user_id
    assert (updated_comment.author_id, updated_comment.created_at) == (
        commenter.user_id,
        FIXED_TIME,
    )
    assert (updated_comment.start_offset, updated_comment.end_offset) == (0, 5)
    assert unit_of_work.comments.find_comment_by_id(comment.comment_id) == updated_comment
    assert unit_of_work.comments.list_comments_of_document(document.document_id) == [
        updated_comment
    ]


def test_updating_an_unknown_comment_returns_none(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work)

    assert (
        unit_of_work.comments.update_comment_body(999_999, "text", FIXED_TIME, owner.user_id)
        is None
    )


def test_delete_reports_whether_a_comment_was_deleted(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work)
    comment = add_comment(unit_of_work, add_document(unit_of_work, owner), owner)

    assert unit_of_work.comments.delete_comment(comment.comment_id) is True
    assert unit_of_work.comments.find_comment_by_id(comment.comment_id) is None
    assert unit_of_work.comments.delete_comment(comment.comment_id) is False


def test_comments_are_counted_per_document_and_documents_without_comments_are_absent(
    unit_of_work: UnitOfWork,
) -> None:
    owner = add_user(unit_of_work, "alice")
    commenter = add_user(unit_of_work, "bob")
    two_comments = add_document(unit_of_work, owner, title="two.txt")
    one_comment = add_document(unit_of_work, owner, title="one.txt")
    no_comments = add_document(unit_of_work, owner, title="none.txt")
    add_comment(unit_of_work, two_comments, owner)
    add_comment(unit_of_work, two_comments, commenter)
    add_comment(unit_of_work, one_comment, commenter)

    counts = unit_of_work.comments.count_comments_by_document(
        [two_comments.document_id, one_comment.document_id, no_comments.document_id]
    )

    assert counts == {two_comments.document_id: 2, one_comment.document_id: 1}


def test_only_the_requested_documents_are_counted(unit_of_work: UnitOfWork) -> None:
    owner = add_user(unit_of_work)
    requested = add_document(unit_of_work, owner, title="requested.txt")
    other = add_document(unit_of_work, owner, title="other.txt")
    add_comment(unit_of_work, requested, owner)
    add_comment(unit_of_work, other, owner)

    counts = unit_of_work.comments.count_comments_by_document([requested.document_id])

    assert counts == {requested.document_id: 1}


def test_counting_comments_of_no_documents_gives_an_empty_result(
    unit_of_work: UnitOfWork,
) -> None:
    assert unit_of_work.comments.count_comments_by_document([]) == {}
