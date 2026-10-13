"""Repositories turn the database's refusals into DatabaseConstraintViolationError.

Each case sends a change the database must refuse and checks which named constraint is
reported. Whether a change *should* be attempted is a service concern, so these tests only
cover the safety net. The transaction is aborted afterwards, so each case has its own.
"""

from collections.abc import Callable

import pytest

from app.domain.comment import Comment
from app.domain.constraint_names import (
    COMMENT_BODY_LENGTH_CHECK,
    COMMENT_OFFSETS_ORDERED_CHECK,
    COMMENTS_AUTHOR_FOREIGN_KEY,
    COMMENTS_LAST_EDITED_BY_FOREIGN_KEY,
    DOCUMENT_CONTENTS_DOCUMENT_FOREIGN_KEY,
    DOCUMENT_CONTENTS_PRIMARY_KEY,
    DOCUMENT_PARTICIPANTS_NUMBER_UNIQUE,
    DOCUMENT_SHARES_PRIMARY_KEY,
    DOCUMENT_SHARES_USER_FOREIGN_KEY,
    DOCUMENTS_OWNER_FOREIGN_KEY,
    REFRESH_TOKENS_HASH_UNIQUE,
    REFRESH_TOKENS_USER_FOREIGN_KEY,
    USERNAME_PATTERN_CHECK,
    USERNAME_UNIQUE_IGNORING_CASE_INDEX,
)
from app.domain.document import Document
from app.domain.exceptions import DatabaseConstraintViolationError
from app.domain.user import User
from app.repositories.unit_of_work import UnitOfWork
from tests.integration.builders import FIXED_TIME, add_comment, add_document, add_user

MISSING_ID = 999_999
VALID_TOKEN_HASH = "a" * 64


class _Scenario:
    """Two users, a document owned by the first, and one comment by the first."""

    def __init__(self, unit_of_work: UnitOfWork) -> None:
        self.unit_of_work = unit_of_work
        self.owner: User = add_user(unit_of_work, "alice")
        self.other_user: User = add_user(unit_of_work, "bob")
        self.document: Document = add_document(unit_of_work, self.owner)
        self.comment: Comment = add_comment(unit_of_work, self.document, self.owner)
        unit_of_work.refresh_tokens.add_refresh_token(
            self.owner.user_id, VALID_TOKEN_HASH, FIXED_TIME, FIXED_TIME
        )
        unit_of_work.document_shares.add_share(
            self.document.document_id, self.other_user.user_id, FIXED_TIME
        )


_REFUSED_WRITES: dict[str, tuple[Callable[[_Scenario], object], str]] = {
    "duplicate username in another letter case": (
        lambda s: s.unit_of_work.users.add_user("ALICE", "hash", FIXED_TIME),
        USERNAME_UNIQUE_IGNORING_CASE_INDEX,
    ),
    "username with a forbidden character": (
        lambda s: s.unit_of_work.users.add_user("bad name", "hash", FIXED_TIME),
        USERNAME_PATTERN_CHECK,
    ),
    "document with an unknown owner": (
        lambda s: s.unit_of_work.documents.add_document(MISSING_ID, "a.txt", FIXED_TIME),
        DOCUMENTS_OWNER_FOREIGN_KEY,
    ),
    "content for an unknown document": (
        lambda s: s.unit_of_work.document_contents.add_content(MISSING_ID, "text"),
        DOCUMENT_CONTENTS_DOCUMENT_FOREIGN_KEY,
    ),
    "second content for a document": (
        lambda s: s.unit_of_work.document_contents.add_content(s.document.document_id, "again"),
        DOCUMENT_CONTENTS_PRIMARY_KEY,
    ),
    "share of the same document with the same user": (
        lambda s: s.unit_of_work.document_shares.add_share(
            s.document.document_id, s.other_user.user_id, FIXED_TIME
        ),
        DOCUMENT_SHARES_PRIMARY_KEY,
    ),
    "share with an unknown user": (
        lambda s: s.unit_of_work.document_shares.add_share(
            s.document.document_id, MISSING_ID, FIXED_TIME
        ),
        DOCUMENT_SHARES_USER_FOREIGN_KEY,
    ),
    "participant number already taken": (
        lambda s: s.unit_of_work.document_participants.add_participant(
            s.document.document_id, s.other_user.user_id, 1, FIXED_TIME
        ),
        DOCUMENT_PARTICIPANTS_NUMBER_UNIQUE,
    ),
    "comment with an empty range": (
        lambda s: s.unit_of_work.comments.add_comment(
            s.document.document_id, s.owner.user_id, 5, 5, "", "text", FIXED_TIME
        ),
        COMMENT_OFFSETS_ORDERED_CHECK,
    ),
    "comment with an empty body": (
        lambda s: s.unit_of_work.comments.add_comment(
            s.document.document_id, s.owner.user_id, 0, 5, "Hello", "", FIXED_TIME
        ),
        COMMENT_BODY_LENGTH_CHECK,
    ),
    "comment by an unknown author": (
        lambda s: s.unit_of_work.comments.add_comment(
            s.document.document_id, MISSING_ID, 0, 5, "Hello", "text", FIXED_TIME
        ),
        COMMENTS_AUTHOR_FOREIGN_KEY,
    ),
    "edit with an empty body": (
        lambda s: s.unit_of_work.comments.update_comment_body(
            s.comment.comment_id, "", FIXED_TIME, s.owner.user_id
        ),
        COMMENT_BODY_LENGTH_CHECK,
    ),
    "edit by an unknown user": (
        lambda s: s.unit_of_work.comments.update_comment_body(
            s.comment.comment_id, "new", FIXED_TIME, MISSING_ID
        ),
        COMMENTS_LAST_EDITED_BY_FOREIGN_KEY,
    ),
    "refresh token for an unknown user": (
        lambda s: s.unit_of_work.refresh_tokens.add_refresh_token(
            MISSING_ID, "b" * 64, FIXED_TIME, FIXED_TIME
        ),
        REFRESH_TOKENS_USER_FOREIGN_KEY,
    ),
    "refresh token hash already stored": (
        lambda s: s.unit_of_work.refresh_tokens.add_refresh_token(
            s.owner.user_id, VALID_TOKEN_HASH, FIXED_TIME, FIXED_TIME
        ),
        REFRESH_TOKENS_HASH_UNIQUE,
    ),
}


@pytest.mark.parametrize("case_name", list(_REFUSED_WRITES))
def test_a_refused_write_reports_the_violated_constraint(
    unit_of_work: UnitOfWork, case_name: str
) -> None:
    refused_write, expected_constraint_name = _REFUSED_WRITES[case_name]
    scenario = _Scenario(unit_of_work)

    with pytest.raises(DatabaseConstraintViolationError) as refusal:
        refused_write(scenario)

    assert refusal.value.constraint_name == expected_constraint_name
    assert expected_constraint_name in str(refusal.value)


@pytest.mark.parametrize(
    "refused_write",
    [
        lambda s: s.unit_of_work.users.add_user("x" * 21, "hash", FIXED_TIME),
        lambda s: s.unit_of_work.documents.add_document(s.owner.user_id, "x" * 256, FIXED_TIME),
        lambda s: s.unit_of_work.refresh_tokens.add_refresh_token(
            s.owner.user_id, "c" * 65, FIXED_TIME, FIXED_TIME
        ),
    ],
    ids=["username too long", "title too long", "token hash too long"],
)
def test_a_value_too_long_for_its_column_is_reported_without_a_constraint_name(
    unit_of_work: UnitOfWork, refused_write: Callable[[_Scenario], object]
) -> None:
    scenario = _Scenario(unit_of_work)

    with pytest.raises(DatabaseConstraintViolationError) as refusal:
        refused_write(scenario)

    assert refusal.value.constraint_name is None
    assert "too long" in str(refusal.value)


def test_the_rejected_data_is_not_leaked_into_the_error_message(unit_of_work: UnitOfWork) -> None:
    secret_password_hash = "argon2-hash-that-must-not-leak"

    with pytest.raises(DatabaseConstraintViolationError) as refusal:
        unit_of_work.users.add_user("bad name", secret_password_hash, FIXED_TIME)

    assert secret_password_hash not in str(refusal.value)
    assert "bad name" not in str(refusal.value)
