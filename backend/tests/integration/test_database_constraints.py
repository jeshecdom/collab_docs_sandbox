"""Proves the constraints of spec section 10 in the database itself, bypassing repositories.

Raw SQL is used on purpose: repositories (and services above them) validate first, so only
direct inserts show that PostgreSQL would refuse bad data on its own.
"""

from collections.abc import Iterator
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg import errors

from app.domain.constraint_names import (
    COMMENT_BODY_LENGTH_CHECK,
    COMMENT_OFFSETS_ORDERED_CHECK,
    DOCUMENT_PARTICIPANTS_NUMBER_UNIQUE,
    DOCUMENT_SHARES_PRIMARY_KEY,
    USERNAME_PATTERN_CHECK,
    USERNAME_UNIQUE_IGNORING_CASE_INDEX,
)
from tests.database_helpers import to_libpq_conninfo

NOW = datetime(2026, 10, 5, 9, 30, tzinfo=UTC)
VALID_TOKEN_HASH = "a" * 64


@pytest.fixture
def connection(clean_database_url: str) -> Iterator[psycopg.Connection[tuple[object, ...]]]:
    """A transaction that is always rolled back, so constraint tests leave no rows behind."""
    with psycopg.connect(to_libpq_conninfo(clean_database_url)) as open_connection:
        yield open_connection
        open_connection.rollback()


def _insert_user(connection: psycopg.Connection[tuple[object, ...]], username: str) -> int:
    row = connection.execute(
        "INSERT INTO users (username, password_hash, created_at) VALUES (%s, 'hash', %s)"
        " RETURNING user_id",
        (username, NOW),
    ).fetchone()
    assert row is not None
    return int(str(row[0]))


def _insert_document(connection: psycopg.Connection[tuple[object, ...]], owner_id: int) -> int:
    row = connection.execute(
        "INSERT INTO documents (owner_id, title, created_at) VALUES (%s, 'notes.txt', %s)"
        " RETURNING document_id",
        (owner_id, NOW),
    ).fetchone()
    assert row is not None
    return int(str(row[0]))


def _insert_comment(
    connection: psycopg.Connection[tuple[object, ...]],
    document_id: int,
    author_id: int,
    start_offset: int = 0,
    end_offset: int = 5,
    body: str = "A comment",
) -> None:
    connection.execute(
        "INSERT INTO comments (document_id, author_id, start_offset, end_offset,"
        " selected_text, body, created_at) VALUES (%s, %s, %s, %s, 'text', %s, %s)",
        (document_id, author_id, start_offset, end_offset, body, NOW),
    )


def _insert_participant(
    connection: psycopg.Connection[tuple[object, ...]],
    document_id: int,
    user_id: int,
    participant_number: int,
) -> None:
    connection.execute(
        "INSERT INTO document_participants"
        " (document_id, user_id, participant_number, first_participated_at)"
        " VALUES (%s, %s, %s, %s)",
        (document_id, user_id, participant_number, NOW),
    )


# --- users -------------------------------------------------------------------------------


def test_username_is_unique_ignoring_letter_case(
    connection: psycopg.Connection[tuple[object, ...]],
) -> None:
    _insert_user(connection, "Alice")

    with pytest.raises(errors.UniqueViolation) as violation:
        _insert_user(connection, "alice")

    assert violation.value.diag.constraint_name == USERNAME_UNIQUE_IGNORING_CASE_INDEX


@pytest.mark.parametrize("valid_username", ["a", "Z", "A_b-9", "x" * 20])
def test_valid_usernames_are_accepted(
    connection: psycopg.Connection[tuple[object, ...]], valid_username: str
) -> None:
    _insert_user(connection, valid_username)


@pytest.mark.parametrize(
    "invalid_username",
    ["", "has space", "dot.name", "bad!", "ümlaut", "emoji\U0001f600", "x" * 21],
)
def test_usernames_outside_the_allowed_pattern_are_rejected(
    connection: psycopg.Connection[tuple[object, ...]], invalid_username: str
) -> None:
    with pytest.raises((errors.CheckViolation, errors.StringDataRightTruncation)):
        _insert_user(connection, invalid_username)


def test_username_pattern_constraint_rejects_a_bad_character_by_name(
    connection: psycopg.Connection[tuple[object, ...]],
) -> None:
    with pytest.raises(errors.CheckViolation) as violation:
        _insert_user(connection, "bad name")

    assert violation.value.diag.constraint_name == USERNAME_PATTERN_CHECK


# --- comments ----------------------------------------------------------------------------


@pytest.fixture
def document_and_author(connection: psycopg.Connection[tuple[object, ...]]) -> tuple[int, int]:
    author_id = _insert_user(connection, "alice")
    return _insert_document(connection, author_id), author_id


@pytest.mark.parametrize(("start_offset", "end_offset"), [(0, 1), (3, 4), (0, 100_000)])
def test_valid_offset_ranges_are_accepted(
    connection: psycopg.Connection[tuple[object, ...]],
    document_and_author: tuple[int, int],
    start_offset: int,
    end_offset: int,
) -> None:
    _insert_comment(connection, *document_and_author, start_offset, end_offset)


@pytest.mark.parametrize(("start_offset", "end_offset"), [(5, 5), (6, 5), (-1, 3), (-3, -1)])
def test_offsets_must_be_non_negative_and_strictly_ordered(
    connection: psycopg.Connection[tuple[object, ...]],
    document_and_author: tuple[int, int],
    start_offset: int,
    end_offset: int,
) -> None:
    with pytest.raises(errors.CheckViolation) as violation:
        _insert_comment(connection, *document_and_author, start_offset, end_offset)

    assert violation.value.diag.constraint_name == COMMENT_OFFSETS_ORDERED_CHECK


@pytest.mark.parametrize("body", ["x", "x" * 2000, "\U0001f600" * 2000])
def test_comment_bodies_of_one_to_two_thousand_characters_are_accepted(
    connection: psycopg.Connection[tuple[object, ...]],
    document_and_author: tuple[int, int],
    body: str,
) -> None:
    # The emoji case shows the limit counts characters, not bytes or UTF-16 units.
    _insert_comment(connection, *document_and_author, body=body)


@pytest.mark.parametrize("body", ["", "x" * 2001, "\U0001f600" * 2001])
def test_comment_bodies_outside_one_to_two_thousand_characters_are_rejected(
    connection: psycopg.Connection[tuple[object, ...]],
    document_and_author: tuple[int, int],
    body: str,
) -> None:
    with pytest.raises(errors.CheckViolation) as violation:
        _insert_comment(connection, *document_and_author, body=body)

    assert violation.value.diag.constraint_name == COMMENT_BODY_LENGTH_CHECK


def test_last_edited_columns_are_optional(
    connection: psycopg.Connection[tuple[object, ...]], document_and_author: tuple[int, int]
) -> None:
    _insert_comment(connection, *document_and_author)

    row = connection.execute("SELECT last_edited_at, last_edited_by FROM comments").fetchone()

    assert row == (None, None)


# --- participants, shares, tokens, keys -----------------------------------------------------


def test_participant_numbers_are_unique_within_a_document(
    connection: psycopg.Connection[tuple[object, ...]],
) -> None:
    owner_id = _insert_user(connection, "alice")
    other_user_id = _insert_user(connection, "bob")
    document_id = _insert_document(connection, owner_id)
    _insert_participant(connection, document_id, owner_id, 1)

    with pytest.raises(errors.UniqueViolation) as violation:
        _insert_participant(connection, document_id, other_user_id, 1)

    assert violation.value.diag.constraint_name == DOCUMENT_PARTICIPANTS_NUMBER_UNIQUE


def test_the_same_participant_number_may_be_used_in_different_documents(
    connection: psycopg.Connection[tuple[object, ...]],
) -> None:
    owner_id = _insert_user(connection, "alice")
    _insert_participant(connection, _insert_document(connection, owner_id), owner_id, 1)
    _insert_participant(connection, _insert_document(connection, owner_id), owner_id, 1)


def test_a_user_is_a_participant_of_a_document_only_once(
    connection: psycopg.Connection[tuple[object, ...]],
) -> None:
    owner_id = _insert_user(connection, "alice")
    document_id = _insert_document(connection, owner_id)
    _insert_participant(connection, document_id, owner_id, 1)

    with pytest.raises(errors.UniqueViolation):
        _insert_participant(connection, document_id, owner_id, 2)


def test_a_document_can_be_shared_with_a_user_only_once(
    connection: psycopg.Connection[tuple[object, ...]],
) -> None:
    owner_id = _insert_user(connection, "alice")
    collaborator_id = _insert_user(connection, "bob")
    document_id = _insert_document(connection, owner_id)
    insert_share = (
        "INSERT INTO document_shares (document_id, user_id, shared_at) VALUES (%s, %s, %s)"
    )
    connection.execute(insert_share, (document_id, collaborator_id, NOW))

    with pytest.raises(errors.UniqueViolation) as violation:
        connection.execute(insert_share, (document_id, collaborator_id, NOW))

    assert violation.value.diag.constraint_name == DOCUMENT_SHARES_PRIMARY_KEY


def test_refresh_token_hashes_are_unique(
    connection: psycopg.Connection[tuple[object, ...]],
) -> None:
    user_id = _insert_user(connection, "alice")
    insert_token = (
        "INSERT INTO refresh_tokens (user_id, token_hash, created_at, expires_at)"
        " VALUES (%s, %s, %s, %s)"
    )
    connection.execute(insert_token, (user_id, VALID_TOKEN_HASH, NOW, NOW))

    with pytest.raises(errors.UniqueViolation):
        connection.execute(insert_token, (user_id, VALID_TOKEN_HASH, NOW, NOW))


def test_a_document_requires_an_existing_owner(
    connection: psycopg.Connection[tuple[object, ...]],
) -> None:
    with pytest.raises(errors.ForeignKeyViolation):
        _insert_document(connection, owner_id=999_999)


def test_primary_keys_are_always_generated_by_the_database(
    connection: psycopg.Connection[tuple[object, ...]],
) -> None:
    with pytest.raises(errors.GeneratedAlways):
        connection.execute(
            "INSERT INTO users (user_id, username, password_hash, created_at)"
            " VALUES (42, 'alice', 'hash', %s)",
            (NOW,),
        )


def test_deleting_a_user_deletes_their_refresh_tokens(
    connection: psycopg.Connection[tuple[object, ...]],
) -> None:
    user_id = _insert_user(connection, "alice")
    connection.execute(
        "INSERT INTO refresh_tokens (user_id, token_hash, created_at, expires_at)"
        " VALUES (%s, %s, %s, %s)",
        (user_id, VALID_TOKEN_HASH, NOW, NOW),
    )

    connection.execute("DELETE FROM users WHERE user_id = %s", (user_id,))

    assert connection.execute("SELECT count(*) FROM refresh_tokens").fetchone() == (0,)
