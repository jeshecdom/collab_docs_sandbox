from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.domain.authenticated_user import AuthenticatedUser
from app.domain.exceptions import InvalidTokenError, TokenExpiredError
from app.services.infrastructure.jwt_access_token_issuer import JwtAccessTokenIssuer
from tests.fakes.fake_clock import FakeClock

SECRET_KEY = "a-test-secret-key-of-at-least-32-bytes"
OTHER_SECRET_KEY = "another-test-secret-of-at-least-32-bytes"


def build_issuer(clock: FakeClock, secret_key: str = SECRET_KEY) -> JwtAccessTokenIssuer:
    return JwtAccessTokenIssuer(
        secret_key=secret_key, token_lifetime=timedelta(minutes=15), clock=clock
    )


def sign(claims: dict[str, object], secret_key: str = SECRET_KEY) -> str:
    return jwt.encode(claims, secret_key, algorithm="HS256")


def test_issued_token_carries_the_claims_of_the_spec() -> None:
    clock = FakeClock(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))
    issuer = build_issuer(clock)

    token = issuer.issue_access_token(AuthenticatedUser(user_id=42, username="alice"))

    claims = jwt.decode(token, SECRET_KEY, algorithms=["HS256"], options={"verify_exp": False})
    assert claims == {
        "sub": "42",
        "username": "alice",
        "iat": int(datetime(2026, 10, 5, 9, 30, tzinfo=UTC).timestamp()),
        "exp": int(datetime(2026, 10, 5, 9, 45, tzinfo=UTC).timestamp()),
    }


def test_issued_token_is_signed_with_hs256() -> None:
    clock = FakeClock(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    token = build_issuer(clock).issue_access_token(AuthenticatedUser(user_id=42, username="alice"))

    assert jwt.get_unverified_header(token)["alg"] == "HS256"


def test_a_token_verifies_back_to_the_user_it_was_issued_for() -> None:
    clock = FakeClock(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))
    issuer = build_issuer(clock)
    token = issuer.issue_access_token(AuthenticatedUser(user_id=42, username="alice"))

    assert issuer.verify_access_token(token) == AuthenticatedUser(user_id=42, username="alice")


def test_a_token_is_still_valid_one_second_before_it_expires() -> None:
    clock = FakeClock(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))
    issuer = build_issuer(clock)
    token = issuer.issue_access_token(AuthenticatedUser(user_id=42, username="alice"))
    clock.advance(timedelta(minutes=15) - timedelta(seconds=1))

    assert issuer.verify_access_token(token).user_id == 42


def test_a_token_is_expired_at_the_moment_its_lifetime_ends() -> None:
    clock = FakeClock(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))
    issuer = build_issuer(clock)
    token = issuer.issue_access_token(AuthenticatedUser(user_id=42, username="alice"))
    clock.advance(timedelta(minutes=15))

    with pytest.raises(TokenExpiredError):
        issuer.verify_access_token(token)


def test_a_token_signed_with_another_key_is_invalid() -> None:
    clock = FakeClock(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))
    forged_token = build_issuer(clock, OTHER_SECRET_KEY).issue_access_token(
        AuthenticatedUser(user_id=42, username="alice")
    )

    with pytest.raises(InvalidTokenError):
        build_issuer(clock).verify_access_token(forged_token)


def test_an_expired_token_signed_with_another_key_is_invalid_not_expired() -> None:
    # The signature is checked before the expiry, so "expired" is only ever said about a token
    # this server really issued.
    clock = FakeClock(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))
    forged_token = build_issuer(clock, OTHER_SECRET_KEY).issue_access_token(
        AuthenticatedUser(user_id=42, username="alice")
    )
    clock.advance(timedelta(hours=1))

    with pytest.raises(InvalidTokenError):
        build_issuer(clock).verify_access_token(forged_token)


def test_a_token_without_a_signature_is_invalid() -> None:
    unsigned_token = jwt.encode(
        {"sub": "42", "username": "alice", "iat": 1_800_000_000, "exp": 1_900_000_000},
        key=None,
        algorithm="none",
    )
    clock = FakeClock(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    with pytest.raises(InvalidTokenError):
        build_issuer(clock).verify_access_token(unsigned_token)


@pytest.mark.parametrize("garbage", ["", "not-a-jwt", "a.b.c", "Bearer abc"])
def test_text_that_is_not_a_token_is_invalid(garbage: str) -> None:
    clock = FakeClock(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    with pytest.raises(InvalidTokenError):
        build_issuer(clock).verify_access_token(garbage)


@pytest.mark.parametrize("missing_claim", ["sub", "username", "iat", "exp"])
def test_a_token_missing_a_required_claim_is_invalid(missing_claim: str) -> None:
    complete_claims: dict[str, object] = {
        "sub": "42",
        "username": "alice",
        "iat": 1_800_000_000,
        "exp": 4_000_000_000,
    }
    token = sign({name: value for name, value in complete_claims.items() if name != missing_claim})
    clock = FakeClock(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    with pytest.raises(InvalidTokenError):
        build_issuer(clock).verify_access_token(token)


def test_a_token_whose_subject_is_not_a_user_id_is_invalid() -> None:
    token = sign({"sub": "alice", "username": "alice", "iat": 1_800_000_000, "exp": 4_000_000_000})
    clock = FakeClock(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    with pytest.raises(InvalidTokenError):
        build_issuer(clock).verify_access_token(token)
