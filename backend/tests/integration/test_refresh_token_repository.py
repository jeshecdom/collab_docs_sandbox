from datetime import timedelta

from app.repositories.unit_of_work import UnitOfWork
from tests.integration.builders import FIXED_TIME, add_user

TOKEN_LIFETIME = timedelta(days=7)


def _token_hash(character: str) -> str:
    return character * 64


def test_added_token_can_be_found_by_hash(unit_of_work: UnitOfWork) -> None:
    user = add_user(unit_of_work)

    token = unit_of_work.refresh_tokens.add_refresh_token(
        user.user_id, _token_hash("a"), FIXED_TIME, FIXED_TIME + TOKEN_LIFETIME
    )

    assert token.refresh_token_id > 0
    assert token.revoked_at is None
    assert unit_of_work.refresh_tokens.find_refresh_token_by_hash(_token_hash("a")) == token


def test_unknown_hash_finds_nothing(unit_of_work: UnitOfWork) -> None:
    assert unit_of_work.refresh_tokens.find_refresh_token_by_hash(_token_hash("z")) is None


def test_a_token_can_be_revoked_only_once(unit_of_work: UnitOfWork) -> None:
    user = add_user(unit_of_work)
    token = unit_of_work.refresh_tokens.add_refresh_token(
        user.user_id, _token_hash("a"), FIXED_TIME, FIXED_TIME + TOKEN_LIFETIME
    )
    revocation_time = FIXED_TIME + timedelta(hours=1)

    first_attempt_won = unit_of_work.refresh_tokens.revoke_refresh_token(
        token.refresh_token_id, revocation_time
    )
    second_attempt_won = unit_of_work.refresh_tokens.revoke_refresh_token(
        token.refresh_token_id, revocation_time + timedelta(hours=1)
    )

    assert (first_attempt_won, second_attempt_won) == (True, False)
    revoked_token = unit_of_work.refresh_tokens.find_refresh_token_by_hash(_token_hash("a"))
    assert revoked_token is not None and revoked_token.revoked_at == revocation_time


def test_revoking_an_unknown_token_reports_failure(unit_of_work: UnitOfWork) -> None:
    assert unit_of_work.refresh_tokens.revoke_refresh_token(999_999, FIXED_TIME) is False


def test_only_expired_tokens_of_the_given_user_are_deleted(unit_of_work: UnitOfWork) -> None:
    user = add_user(unit_of_work, "alice")
    other_user = add_user(unit_of_work, "bob")
    now = FIXED_TIME + timedelta(days=10)
    tokens = unit_of_work.refresh_tokens
    tokens.add_refresh_token(
        user.user_id, _token_hash("a"), FIXED_TIME, FIXED_TIME + TOKEN_LIFETIME
    )
    tokens.add_refresh_token(user.user_id, _token_hash("b"), now, now + TOKEN_LIFETIME)
    tokens.add_refresh_token(
        other_user.user_id, _token_hash("c"), FIXED_TIME, FIXED_TIME + TOKEN_LIFETIME
    )

    deleted_count = tokens.delete_expired_refresh_tokens_of_user(user.user_id, now)

    assert deleted_count == 1
    assert tokens.find_refresh_token_by_hash(_token_hash("a")) is None
    assert tokens.find_refresh_token_by_hash(_token_hash("b")) is not None
    assert tokens.find_refresh_token_by_hash(_token_hash("c")) is not None
