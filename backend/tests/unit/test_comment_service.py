from datetime import UTC, datetime, timedelta
from typing import NoReturn

import pytest

from app.domain.authenticated_user import AuthenticatedUser
from app.domain.comment_view import CommentView
from app.domain.constants import COMMENT_BODY_MAX_LENGTH
from app.domain.constraint_names import (
    COMMENTS_AUTHOR_FOREIGN_KEY,
    COMMENTS_DOCUMENT_FOREIGN_KEY,
    DOCUMENT_PARTICIPANTS_USER_FOREIGN_KEY,
)
from app.domain.exceptions import (
    CommentNotFoundError,
    DatabaseConstraintViolationError,
    DocumentNotFoundError,
    InvalidCommentBodyError,
    InvalidRangeError,
    PermissionDeniedError,
    SelectionMismatchError,
    UserNotFoundError,
)
from tests.fakes.fake_clock import FakeClock
from tests.fakes.in_memory_persistence import FakeCommentRepository
from tests.unit.document_test_setup import DocumentTestSetup, build_document_test_setup

NOON = datetime(2026, 10, 5, 12, 0, tzinfo=UTC)
ONE_HOUR = timedelta(hours=1)
NOT_AN_EXISTING_DOCUMENT_ID = 9999
NOT_AN_EXISTING_COMMENT_ID = 7777


def build_setup() -> DocumentTestSetup:
    return build_document_test_setup(FakeClock(NOON), max_document_lines=1000, max_line_length=500)


def post_comment(
    setup: DocumentTestSetup,
    author: AuthenticatedUser,
    document_id: int,
    start_offset: int,
    end_offset: int,
    selected_text: str,
    body: str,
) -> CommentView:
    return setup.comment_service.create_comment(
        author, document_id, start_offset, end_offset, selected_text, body
    )


def set_up_shared_document(
    setup: DocumentTestSetup, content: str
) -> tuple[AuthenticatedUser, AuthenticatedUser, int]:
    """Alice owns a document with the given content, shared with bob."""
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", content, NOON)
    setup.add_share(document_id, bob, NOON)
    return alice, bob, document_id


# --- creating (FR-C1, FR-C2, FR-C3) ---


def test_a_viewer_comments_on_a_range_of_the_document() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")

    comment = post_comment(setup, bob, document_id, 7, 12, "world", "Which world?")

    assert comment.comment_id > 0
    assert comment.document_id == document_id
    assert (comment.author.user_id, comment.author.username) == (bob.user_id, "bob")
    assert (comment.start_offset, comment.end_offset) == (7, 12)
    assert comment.selected_text == "world"
    assert comment.body == "Which world?"
    assert comment.created_at == NOON
    assert comment.last_edited_at is None
    assert comment.last_edited_by is None
    assert setup.comment_service.list_comments_of_document(alice, document_id) == [comment]


def test_the_owner_can_comment_too() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")

    comment = post_comment(setup, alice, document_id, 0, 5, "Hello", "Nice start")

    assert comment.author.user_id == alice.user_id


def test_a_range_may_span_several_lines() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "first\nsecond\nthird")

    comment = post_comment(setup, alice, document_id, 3, 14, "st\nsecond\nt", "Spans lines")

    assert comment.selected_text == "st\nsecond\nt"


def test_the_range_may_cover_the_whole_document() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "abc")

    comment = post_comment(setup, alice, document_id, 0, 3, "abc", "Everything")

    assert (comment.start_offset, comment.end_offset) == (0, 3)


def test_offsets_count_unicode_code_points_not_utf16_units() -> None:
    setup = build_setup()
    # "😀" is one code point (two UTF-16 units), so the text has 5 code points.
    alice, _, document_id = set_up_shared_document(setup, "a😀b😀c")

    comment = post_comment(setup, alice, document_id, 1, 4, "😀b😀", "Emoji around b")

    assert (comment.start_offset, comment.end_offset) == (1, 4)
    assert comment.selected_text == "😀b😀"


def test_offsets_counted_in_utf16_units_are_rejected() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "a😀b😀c")

    # A client that forgot to convert would send 1 to 5 for "😀b😀", since each emoji takes
    # two UTF-16 units. The range is inside the text, so the selected text exposes the bug.
    with pytest.raises(SelectionMismatchError):
        post_comment(setup, alice, document_id, 1, 5, "😀b😀", "Wrong offsets")

    # The end of the text is at 5 code points; 7 is only its length in UTF-16 units.
    with pytest.raises(InvalidRangeError):
        post_comment(setup, alice, document_id, 3, 7, "😀c", "Wrong offsets")


@pytest.mark.parametrize(
    ("start_offset", "end_offset"),
    [
        (-1, 3),  # starts before the text
        (2, 2),  # empty
        (3, 2),  # reversed
        (0, 14),  # ends after the text, which has 13 characters
        (13, 14),  # starts at the end
        (14, 20),  # lies after the text
        (0, 10**30),  # larger than any database integer
    ],
)
def test_a_range_that_is_empty_or_outside_the_document_is_rejected(
    start_offset: int, end_offset: int
) -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")

    with pytest.raises(InvalidRangeError) as raised:
        post_comment(setup, alice, document_id, start_offset, end_offset, "He", "Body")

    assert raised.value.error_code == "invalid_range"
    assert setup.comment_service.list_comments_of_document(alice, document_id) == []


@pytest.mark.parametrize(
    "selected_text",
    ["", "hello", "Hello, world!", "Hell", "Hellox"],
)
def test_selected_text_that_differs_from_the_document_text_is_rejected(
    selected_text: str,
) -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")

    with pytest.raises(SelectionMismatchError) as raised:
        post_comment(setup, alice, document_id, 0, 5, selected_text, "Body")

    assert raised.value.error_code == "selection_mismatch"
    assert setup.comment_service.list_comments_of_document(alice, document_id) == []


@pytest.mark.parametrize(
    "invalid_body",
    [
        "",
        "   ",
        " \n\t ",
        " ",
        "x" * (COMMENT_BODY_MAX_LENGTH + 1),
        "😀" * (COMMENT_BODY_MAX_LENGTH + 1),
        "has a nul \x00 inside",
        "lone surrogate \ud800",
    ],
)
def test_a_body_that_is_blank_too_long_or_unstorable_is_rejected(invalid_body: str) -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")

    with pytest.raises(InvalidCommentBodyError) as raised:
        post_comment(setup, alice, document_id, 0, 5, "Hello", invalid_body)

    assert raised.value.error_code == "invalid_comment_body"
    assert setup.comment_service.list_comments_of_document(alice, document_id) == []


@pytest.mark.parametrize(
    "valid_body", ["x", "x" * COMMENT_BODY_MAX_LENGTH, "😀" * 2000, "  padded \n"]
)
def test_a_body_of_1_to_2000_characters_is_accepted_counting_code_points_and_kept_as_typed(
    valid_body: str,
) -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")

    comment = post_comment(setup, alice, document_id, 0, 5, "Hello", valid_body)

    assert comment.body == valid_body


def test_the_range_is_checked_before_the_selected_text_and_the_body() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")

    with pytest.raises(InvalidRangeError):
        post_comment(setup, alice, document_id, 5, 5, "wrong", "")


def test_the_selected_text_is_checked_before_the_body() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")

    with pytest.raises(SelectionMismatchError):
        post_comment(setup, alice, document_id, 0, 5, "wrong", "")


def test_a_user_without_access_cannot_comment_and_is_told_the_document_does_not_exist() -> None:
    setup = build_setup()
    _, _, document_id = set_up_shared_document(setup, "Hello, world!")
    carol = setup.add_user("carol")

    with pytest.raises(DocumentNotFoundError):
        post_comment(setup, carol, document_id, 0, 5, "Hello", "Let me in")


def test_commenting_on_a_document_that_does_not_exist_is_rejected() -> None:
    setup = build_setup()
    alice = setup.add_user("alice")

    with pytest.raises(DocumentNotFoundError):
        post_comment(setup, alice, NOT_AN_EXISTING_DOCUMENT_ID, 0, 5, "Hello", "Body")


def test_a_user_who_lost_access_cannot_comment() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    with pytest.raises(DocumentNotFoundError):
        post_comment(setup, bob, document_id, 0, 5, "Hello", "Still here?")


def test_a_comment_is_created_at_the_current_time() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")
    setup.clock.advance(ONE_HOUR)

    comment = post_comment(setup, alice, document_id, 0, 5, "Hello", "Later")

    assert comment.created_at == NOON + ONE_HOUR


def test_a_failure_while_saving_rolls_everything_back_including_the_participant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")

    def fail_unexpectedly(*_: object, **__: object) -> NoReturn:
        raise DatabaseConstraintViolationError("unexpected", None)

    with monkeypatch.context() as failing_repository:
        failing_repository.setattr(FakeCommentRepository, "add_comment", fail_unexpectedly)
        with pytest.raises(DatabaseConstraintViolationError):
            post_comment(setup, bob, document_id, 0, 5, "Hello", "Fails")

    # Bob's failed attempt did not take participant number 1, so alice gets it.
    comment = post_comment(setup, alice, document_id, 0, 5, "Hello", "Works")
    assert comment.author.participant_number == 1


@pytest.mark.parametrize(
    ("violated_constraint", "expected_error"),
    [
        (COMMENTS_AUTHOR_FOREIGN_KEY, UserNotFoundError),
        (DOCUMENT_PARTICIPANTS_USER_FOREIGN_KEY, UserNotFoundError),
        (COMMENTS_DOCUMENT_FOREIGN_KEY, DatabaseConstraintViolationError),
        (None, DatabaseConstraintViolationError),
    ],
)
def test_a_constraint_violation_while_saving_becomes_the_matching_domain_error(
    monkeypatch: pytest.MonkeyPatch,
    violated_constraint: str | None,
    expected_error: type[Exception],
) -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")

    def fail_with_the_constraint(*_: object, **__: object) -> NoReturn:
        raise DatabaseConstraintViolationError("refused", violated_constraint)

    monkeypatch.setattr(FakeCommentRepository, "add_comment", fail_with_the_constraint)

    with pytest.raises(expected_error):
        post_comment(setup, alice, document_id, 0, 5, "Hello", "Body")


# --- participant numbers (FR-C7) ---


def test_users_get_participant_numbers_in_the_order_of_their_first_comment() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")

    bobs_comment = post_comment(setup, bob, document_id, 0, 5, "Hello", "Bob first")
    alices_comment = post_comment(setup, alice, document_id, 7, 12, "world", "Alice second")

    assert bobs_comment.author.participant_number == 1
    assert alices_comment.author.participant_number == 2


def test_a_user_keeps_their_number_on_later_comments() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    post_comment(setup, alice, document_id, 0, 5, "Hello", "First")
    post_comment(setup, bob, document_id, 0, 5, "Hello", "Second")

    later_comment = post_comment(setup, bob, document_id, 7, 12, "world", "Third")

    assert later_comment.author.participant_number == 2


def test_numbers_are_counted_separately_for_each_document() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    other_document_id = setup.add_document(alice, "other.txt", "Other text", NOON)
    setup.add_share(other_document_id, bob, NOON)
    post_comment(setup, alice, document_id, 0, 5, "Hello", "Alice on the first document")

    comment = post_comment(setup, bob, other_document_id, 0, 5, "Other", "Bob on the second")

    assert comment.author.participant_number == 1


def test_the_number_is_kept_after_the_user_deletes_all_their_comments() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    first_comment = post_comment(setup, alice, document_id, 0, 5, "Hello", "Alice is 1")
    post_comment(setup, bob, document_id, 0, 5, "Hello", "Bob is 2")
    setup.comment_service.delete_comment(alice, document_id, first_comment.comment_id)

    new_comment = post_comment(setup, alice, document_id, 7, 12, "world", "Alice is still 1")

    assert new_comment.author.participant_number == 1


def test_the_number_is_kept_after_the_user_loses_access_and_gets_it_back() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    post_comment(setup, alice, document_id, 0, 5, "Hello", "Alice is 1")
    post_comment(setup, bob, document_id, 0, 5, "Hello", "Bob is 2")
    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)
    carol = setup.add_user("carol")
    setup.add_share(document_id, carol, NOON)
    carols_comment = post_comment(setup, carol, document_id, 0, 5, "Hello", "Carol is 3")
    setup.add_share(document_id, bob, NOON)

    bobs_new_comment = post_comment(setup, bob, document_id, 7, 12, "world", "Bob is still 2")

    assert carols_comment.author.participant_number == 3
    assert bobs_new_comment.author.participant_number == 2


def test_a_rejected_first_comment_does_not_use_up_a_number() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    with pytest.raises(InvalidCommentBodyError):
        post_comment(setup, bob, document_id, 0, 5, "Hello", "")

    alices_comment = post_comment(setup, alice, document_id, 0, 5, "Hello", "Alice is 1")
    bobs_comment = post_comment(setup, bob, document_id, 0, 5, "Hello", "Bob is 2")

    assert alices_comment.author.participant_number == 1
    assert bobs_comment.author.participant_number == 2


# --- listing (FR-C6, FR-H4) ---


def test_comments_are_listed_oldest_first_with_authors_and_numbers() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    first = post_comment(setup, bob, document_id, 7, 12, "world", "Posted first")
    setup.clock.advance(ONE_HOUR)
    second = post_comment(setup, alice, document_id, 0, 5, "Hello", "Posted second")

    comments = setup.comment_service.list_comments_of_document(bob, document_id)

    assert [comment.comment_id for comment in comments] == [first.comment_id, second.comment_id]
    assert [comment.author.username for comment in comments] == ["bob", "alice"]
    assert [comment.author.participant_number for comment in comments] == [1, 2]


def test_a_document_without_comments_lists_none() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")

    assert setup.comment_service.list_comments_of_document(alice, document_id) == []


def test_only_the_comments_of_the_requested_document_are_listed() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")
    other_document_id = setup.add_document(alice, "other.txt", "Other text", NOON)
    post_comment(setup, alice, other_document_id, 0, 5, "Other", "On the other document")

    assert setup.comment_service.list_comments_of_document(alice, document_id) == []


def test_a_user_without_access_cannot_list_comments() -> None:
    setup = build_setup()
    _, _, document_id = set_up_shared_document(setup, "Hello, world!")
    carol = setup.add_user("carol")

    with pytest.raises(DocumentNotFoundError):
        setup.comment_service.list_comments_of_document(carol, document_id)


def test_comments_of_a_user_who_lost_access_stay_on_the_document() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    post_comment(setup, bob, document_id, 0, 5, "Hello", "Bob was here")
    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    comments = setup.comment_service.list_comments_of_document(alice, document_id)

    assert [(c.author.username, c.author.participant_number, c.body) for c in comments] == [
        ("bob", 1, "Bob was here")
    ]


# --- editing (FR-C4) ---


def test_the_author_edits_their_own_comment() -> None:
    setup = build_setup()
    _, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, bob, document_id, 7, 12, "world", "Original")
    setup.clock.advance(ONE_HOUR)

    edited = setup.comment_service.edit_comment(bob, document_id, comment.comment_id, "Changed")

    assert edited.body == "Changed"
    assert edited.last_edited_at == NOON + ONE_HOUR
    assert edited.last_edited_by is not None
    assert (edited.last_edited_by.user_id, edited.last_edited_by.username) == (
        bob.user_id,
        "bob",
    )
    assert edited.created_at == NOON
    assert edited.author == comment.author
    assert (edited.start_offset, edited.end_offset, edited.selected_text) == (7, 12, "world")


def test_the_owner_edits_the_comment_of_a_collaborator_and_is_recorded_as_the_editor() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, bob, document_id, 7, 12, "world", "Rude words")
    setup.clock.advance(ONE_HOUR)

    edited = setup.comment_service.edit_comment(alice, document_id, comment.comment_id, "Polite")

    assert edited.body == "Polite"
    assert edited.author.username == "bob"
    assert edited.last_edited_by is not None
    assert (edited.last_edited_by.user_id, edited.last_edited_by.username) == (
        alice.user_id,
        "alice",
    )
    assert edited.last_edited_at == NOON + ONE_HOUR
    listed = setup.comment_service.list_comments_of_document(bob, document_id)
    assert listed == [edited]


def test_a_collaborator_cannot_edit_the_comment_of_someone_else() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    carol = setup.add_user("carol")
    setup.add_share(document_id, carol, NOON)
    comment = post_comment(setup, alice, document_id, 0, 5, "Hello", "Alice's words")

    for editor in (bob, carol):
        with pytest.raises(PermissionDeniedError) as raised:
            setup.comment_service.edit_comment(editor, document_id, comment.comment_id, "Hijacked")
        assert raised.value.error_code == "not_allowed"

    assert setup.comment_service.list_comments_of_document(alice, document_id) == [comment]


def test_a_rejected_edit_leaves_the_comment_unchanged() -> None:
    setup = build_setup()
    _, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, bob, document_id, 7, 12, "world", "Original")

    with pytest.raises(InvalidCommentBodyError):
        setup.comment_service.edit_comment(bob, document_id, comment.comment_id, "")
    with pytest.raises(InvalidCommentBodyError):
        setup.comment_service.edit_comment(bob, document_id, comment.comment_id, " \n\t ")
    with pytest.raises(InvalidCommentBodyError):
        setup.comment_service.edit_comment(
            bob, document_id, comment.comment_id, "x" * (COMMENT_BODY_MAX_LENGTH + 1)
        )

    assert setup.comment_service.list_comments_of_document(bob, document_id) == [comment]


def test_the_permission_is_checked_before_the_new_body() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, alice, document_id, 0, 5, "Hello", "Alice's words")

    with pytest.raises(PermissionDeniedError):
        setup.comment_service.edit_comment(bob, document_id, comment.comment_id, "")


def test_editing_a_comment_that_does_not_exist_is_rejected() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")

    with pytest.raises(CommentNotFoundError) as raised:
        setup.comment_service.edit_comment(alice, document_id, NOT_AN_EXISTING_COMMENT_ID, "Body")

    assert raised.value.error_code == "comment_not_found"


def test_a_comment_cannot_be_edited_through_another_document() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")
    other_document_id = setup.add_document(alice, "other.txt", "Other text", NOON)
    comment = post_comment(setup, alice, other_document_id, 0, 5, "Other", "Original")

    with pytest.raises(CommentNotFoundError):
        setup.comment_service.edit_comment(alice, document_id, comment.comment_id, "Changed")

    listed = setup.comment_service.list_comments_of_document(alice, other_document_id)
    assert listed == [comment]


def test_a_user_without_access_cannot_edit_even_their_own_comment() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, bob, document_id, 0, 5, "Hello", "Original")
    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    with pytest.raises(DocumentNotFoundError):
        setup.comment_service.edit_comment(bob, document_id, comment.comment_id, "Changed")


def test_the_owner_can_still_edit_comments_of_a_user_who_lost_access() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, bob, document_id, 0, 5, "Hello", "Original")
    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    edited = setup.comment_service.edit_comment(alice, document_id, comment.comment_id, "Changed")

    assert edited.body == "Changed"
    assert edited.author.participant_number == 1


def test_editing_a_comment_deleted_in_the_meantime_reports_it_as_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = build_setup()
    _, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, bob, document_id, 0, 5, "Hello", "Original")
    # Another request deletes the comment between this request's lookup and its update.
    monkeypatch.setattr(FakeCommentRepository, "update_comment_body", lambda *_: None)

    with pytest.raises(CommentNotFoundError):
        setup.comment_service.edit_comment(bob, document_id, comment.comment_id, "Changed")


# --- deleting (FR-C5) ---


def test_the_author_deletes_their_own_comment() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, bob, document_id, 0, 5, "Hello", "Regret")

    setup.comment_service.delete_comment(bob, document_id, comment.comment_id)

    assert setup.comment_service.list_comments_of_document(alice, document_id) == []


def test_the_owner_deletes_the_comment_of_a_collaborator() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, bob, document_id, 0, 5, "Hello", "Spam")

    setup.comment_service.delete_comment(alice, document_id, comment.comment_id)

    assert setup.comment_service.list_comments_of_document(alice, document_id) == []


def test_a_collaborator_cannot_delete_the_comment_of_someone_else() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, alice, document_id, 0, 5, "Hello", "Alice's words")

    with pytest.raises(PermissionDeniedError) as raised:
        setup.comment_service.delete_comment(bob, document_id, comment.comment_id)

    assert raised.value.error_code == "not_allowed"
    assert setup.comment_service.list_comments_of_document(alice, document_id) == [comment]


def test_deleting_a_comment_that_does_not_exist_is_rejected() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")

    with pytest.raises(CommentNotFoundError):
        setup.comment_service.delete_comment(alice, document_id, NOT_AN_EXISTING_COMMENT_ID)


def test_a_comment_cannot_be_deleted_through_another_document() -> None:
    setup = build_setup()
    alice, _, document_id = set_up_shared_document(setup, "Hello, world!")
    other_document_id = setup.add_document(alice, "other.txt", "Other text", NOON)
    comment = post_comment(setup, alice, other_document_id, 0, 5, "Other", "Keep me")

    with pytest.raises(CommentNotFoundError):
        setup.comment_service.delete_comment(alice, document_id, comment.comment_id)

    listed = setup.comment_service.list_comments_of_document(alice, other_document_id)
    assert listed == [comment]


def test_a_user_without_access_cannot_delete_even_their_own_comment() -> None:
    setup = build_setup()
    alice, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, bob, document_id, 0, 5, "Hello", "Mine")
    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    with pytest.raises(DocumentNotFoundError):
        setup.comment_service.delete_comment(bob, document_id, comment.comment_id)


def test_deleting_a_comment_removed_in_the_meantime_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = build_setup()
    _, bob, document_id = set_up_shared_document(setup, "Hello, world!")
    comment = post_comment(setup, bob, document_id, 0, 5, "Hello", "Mine")
    # Another request deletes the comment between this request's lookup and its delete.
    monkeypatch.setattr(FakeCommentRepository, "delete_comment", lambda *_: False)

    setup.comment_service.delete_comment(bob, document_id, comment.comment_id)
