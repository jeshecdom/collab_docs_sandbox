from datetime import UTC, datetime, timedelta

import pytest

from app.domain.authenticated_user import AuthenticatedUser
from app.domain.exceptions import (
    InvalidCredentialsError,
    InvalidPasswordError,
    InvalidRefreshTokenError,
    InvalidTokenError,
    TokenExpiredError,
    UsernameTakenError,
)
from tests.fakes.fake_clock import FakeClock
from tests.fakes.fake_refresh_token_hasher import HASH_PREFIX
from tests.fakes.in_memory_persistence import FakeRefreshTokenRepository
from tests.unit.authentication_test_setup import (
    AuthenticationTestSetup,
    build_authentication_test_setup,
)


def stored_form_of(refresh_token: str) -> str:
    return HASH_PREFIX + refresh_token


def build_setup(
    current_time: datetime, refresh_tokens_to_generate: list[str]
) -> AuthenticationTestSetup:
    return build_authentication_test_setup(
        clock=FakeClock(current_time),
        refresh_token_lifetime=timedelta(days=7),
        refresh_tokens_to_generate=refresh_tokens_to_generate,
    )


# --- sign up (FR-A1) ---


def test_sign_up_logs_the_new_user_in_immediately() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["refresh-token-of-alice"])

    session = setup.auth_service.sign_up("alice", "long-enough-password")

    assert session.user.username == "alice"
    assert session.refresh_token == "refresh-token-of-alice"
    assert setup.auth_service.authenticate_access_token(session.access_token) == AuthenticatedUser(
        user_id=session.user.user_id, username="alice"
    )


def test_sign_up_stores_only_the_hash_of_the_refresh_token() -> None:
    sign_up_time = datetime(2026, 10, 5, 9, 30, tzinfo=UTC)
    setup = build_setup(sign_up_time, ["refresh-token-of-alice"])

    session = setup.auth_service.sign_up("alice", "long-enough-password")

    stored_tokens = list(setup.database.tables.refresh_tokens.values())
    assert len(stored_tokens) == 1
    assert stored_tokens[0].user_id == session.user.user_id
    assert stored_tokens[0].token_hash == stored_form_of("refresh-token-of-alice")
    assert stored_tokens[0].created_at == sign_up_time
    assert stored_tokens[0].expires_at == datetime(2026, 10, 12, 9, 30, tzinfo=UTC)
    assert stored_tokens[0].revoked_at is None


def test_sign_up_with_a_taken_username_creates_no_session() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["token-1", "token-2"])
    setup.auth_service.sign_up("alice", "first-password")

    with pytest.raises(UsernameTakenError):
        setup.auth_service.sign_up("ALICE", "second-password")

    assert len(setup.database.tables.refresh_tokens) == 1


def test_sign_up_with_an_invalid_password_creates_no_account() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["token-1"])

    with pytest.raises(InvalidPasswordError):
        setup.auth_service.sign_up("alice", "short")

    assert setup.database.tables.users == {}
    assert setup.database.tables.refresh_tokens == {}


# --- log in (FR-A4) ---


def test_log_in_returns_a_session_for_the_right_credentials() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["signup-token", "login-token"])
    signed_up = setup.auth_service.sign_up("alice", "right-password")

    session = setup.auth_service.log_in("alice", "right-password")

    assert session.user == signed_up.user
    assert session.refresh_token == "login-token"
    assert setup.auth_service.authenticate_access_token(session.access_token).username == "alice"


def test_log_in_with_a_wrong_password_creates_no_session() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["signup-token", "login-token"])
    setup.auth_service.sign_up("alice", "right-password")

    with pytest.raises(InvalidCredentialsError):
        setup.auth_service.log_in("alice", "wrong-password")

    assert len(setup.database.tables.refresh_tokens) == 1


def test_log_in_deletes_only_the_expired_refresh_tokens_of_that_user() -> None:
    setup = build_setup(
        datetime(2026, 10, 1, 12, 0, tzinfo=UTC),
        ["alice-old", "bob-old", "alice-recent", "alice-login"],
    )
    setup.auth_service.sign_up("alice", "alice-password")
    setup.auth_service.sign_up("bob", "bob-password")
    # Both old tokens expire on 2026-10-08. Alice's second token is created 6 days later.
    setup.clock.advance(timedelta(days=6))
    setup.auth_service.log_in("alice", "alice-password")
    # On 2026-10-09 the first two tokens are expired and the one made on 2026-10-07 is not.
    setup.clock.advance(timedelta(days=3))

    setup.auth_service.log_in("alice", "alice-password")

    remaining_hashes = {token.token_hash for token in setup.database.tables.refresh_tokens.values()}
    assert remaining_hashes == {
        stored_form_of(
            "bob-old"
        ),  # expired too, but it is Bob's: only the logging-in user is cleaned
        stored_form_of("alice-recent"),
        stored_form_of("alice-login"),
    }


# --- refresh with rotation (FR-A5) ---


def test_refresh_session_issues_new_tokens_and_revokes_the_presented_one() -> None:
    sign_up_time = datetime(2026, 10, 5, 9, 30, tzinfo=UTC)
    setup = build_setup(sign_up_time, ["first-token", "second-token"])
    first_session = setup.auth_service.sign_up("alice", "long-enough-password")
    setup.clock.advance(timedelta(hours=2))

    second_session = setup.auth_service.refresh_session("first-token")

    assert second_session.user == first_session.user
    assert second_session.refresh_token == "second-token"
    tokens_by_hash = {t.token_hash: t for t in setup.database.tables.refresh_tokens.values()}
    assert tokens_by_hash[stored_form_of("first-token")].revoked_at == datetime(
        2026, 10, 5, 11, 30, tzinfo=UTC
    )
    assert tokens_by_hash[stored_form_of("second-token")].revoked_at is None
    assert tokens_by_hash[stored_form_of("second-token")].expires_at == datetime(
        2026, 10, 12, 11, 30, tzinfo=UTC
    )


def test_a_rotated_refresh_token_cannot_be_used_twice() -> None:
    setup = build_setup(
        datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token", "second-token", "third-token"]
    )
    setup.auth_service.sign_up("alice", "long-enough-password")
    setup.auth_service.refresh_session("first-token")

    with pytest.raises(InvalidRefreshTokenError):
        setup.auth_service.refresh_session("first-token")

    assert len(setup.database.tables.refresh_tokens) == 2


def test_the_token_issued_by_a_refresh_can_be_refreshed_again() -> None:
    setup = build_setup(
        datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token", "second-token", "third-token"]
    )
    setup.auth_service.sign_up("alice", "long-enough-password")
    setup.auth_service.refresh_session("first-token")

    third_session = setup.auth_service.refresh_session("second-token")

    assert third_session.refresh_token == "third-token"


def test_refresh_session_rejects_an_unknown_token() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token"])
    setup.auth_service.sign_up("alice", "long-enough-password")

    with pytest.raises(InvalidRefreshTokenError):
        setup.auth_service.refresh_session("never-issued")


@pytest.mark.parametrize("missing_token", [None, ""])
def test_refresh_session_rejects_a_missing_token(missing_token: str | None) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), [])

    with pytest.raises(InvalidRefreshTokenError):
        setup.auth_service.refresh_session(missing_token)


def test_refresh_session_accepts_a_token_one_second_before_it_expires() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token", "second-token"])
    setup.auth_service.sign_up("alice", "long-enough-password")
    # The token was issued with a 7-day lifetime.
    setup.clock.advance(timedelta(days=7) - timedelta(seconds=1))

    session = setup.auth_service.refresh_session("first-token")

    assert session.refresh_token == "second-token"


def test_refresh_session_rejects_a_token_at_the_moment_it_expires() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token", "second-token"])
    setup.auth_service.sign_up("alice", "long-enough-password")
    setup.clock.advance(timedelta(days=7))

    with pytest.raises(InvalidRefreshTokenError):
        setup.auth_service.refresh_session("first-token")


def test_refresh_session_rejects_a_token_revoked_by_logout() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token", "second-token"])
    setup.auth_service.sign_up("alice", "long-enough-password")
    setup.auth_service.log_out("first-token")

    with pytest.raises(InvalidRefreshTokenError):
        setup.auth_service.refresh_session("first-token")


def test_refresh_session_issues_nothing_when_another_request_revoked_the_token_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token", "second-token"])
    setup.auth_service.sign_up("alice", "long-enough-password")
    # Both requests read the token as valid, but this one loses the atomic revoke.
    monkeypatch.setattr(
        FakeRefreshTokenRepository, "revoke_refresh_token", lambda self, token_id, when: False
    )

    with pytest.raises(InvalidRefreshTokenError):
        setup.auth_service.refresh_session("first-token")

    assert len(setup.database.tables.refresh_tokens) == 1


# --- log out (FR-A6) ---


def test_log_out_revokes_the_refresh_token() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token"])
    setup.auth_service.sign_up("alice", "long-enough-password")
    setup.clock.advance(timedelta(minutes=10))

    setup.auth_service.log_out("first-token")

    stored_token = next(iter(setup.database.tables.refresh_tokens.values()))
    assert stored_token.revoked_at == datetime(2026, 10, 5, 9, 40, tzinfo=UTC)


def test_log_out_twice_keeps_the_first_revocation_time() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token"])
    setup.auth_service.sign_up("alice", "long-enough-password")
    setup.clock.advance(timedelta(minutes=10))
    setup.auth_service.log_out("first-token")
    setup.clock.advance(timedelta(minutes=10))

    setup.auth_service.log_out("first-token")

    stored_token = next(iter(setup.database.tables.refresh_tokens.values()))
    assert stored_token.revoked_at == datetime(2026, 10, 5, 9, 40, tzinfo=UTC)


@pytest.mark.parametrize("token_that_revokes_nothing", [None, "", "never-issued"])
def test_log_out_with_a_missing_or_unknown_token_changes_nothing(
    token_that_revokes_nothing: str | None,
) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token"])
    setup.auth_service.sign_up("alice", "long-enough-password")

    setup.auth_service.log_out(token_that_revokes_nothing)

    stored_token = next(iter(setup.database.tables.refresh_tokens.values()))
    assert stored_token.revoked_at is None


def test_log_out_does_not_affect_the_users_other_sessions() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["laptop-token", "phone-token"])
    setup.auth_service.sign_up("alice", "long-enough-password")
    setup.auth_service.log_in("alice", "long-enough-password")

    setup.auth_service.log_out("laptop-token")

    tokens_by_hash = {t.token_hash: t for t in setup.database.tables.refresh_tokens.values()}
    assert tokens_by_hash[stored_form_of("phone-token")].revoked_at is None


# --- access tokens ---


def test_authenticate_access_token_returns_the_user_of_a_valid_token() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token"])
    session = setup.auth_service.sign_up("alice", "long-enough-password")

    authenticated_user = setup.auth_service.authenticate_access_token(session.access_token)

    assert authenticated_user == AuthenticatedUser(user_id=session.user.user_id, username="alice")


def test_authenticate_access_token_rejects_an_unknown_token() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), [])

    with pytest.raises(InvalidTokenError):
        setup.auth_service.authenticate_access_token("not-a-token-we-issued")


def test_authenticate_access_token_reports_an_expired_token_as_expired() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["first-token"])
    session = setup.auth_service.sign_up("alice", "long-enough-password")
    setup.access_token_issuer.expire_token(session.access_token)

    with pytest.raises(TokenExpiredError):
        setup.auth_service.authenticate_access_token(session.access_token)


def test_log_in_succeeds_even_when_deleting_expired_tokens_fails(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC), ["signup-token", "login-token"])
    setup.auth_service.sign_up("alice", "right-password")

    def fail_to_delete(*arguments: object, **keyword_arguments: object) -> int:
        raise RuntimeError("the cleanup statement failed")

    monkeypatch.setattr(
        FakeRefreshTokenRepository, "delete_expired_refresh_tokens_of_user", fail_to_delete
    )

    session = setup.auth_service.log_in("alice", "right-password")

    assert session.refresh_token == "login-token"
    assert stored_form_of("login-token") in {
        token.token_hash for token in setup.database.tables.refresh_tokens.values()
    }
    assert "Could not delete the expired refresh tokens" in caplog.text
