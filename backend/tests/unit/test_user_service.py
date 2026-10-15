from datetime import UTC, datetime, timedelta

import pytest

from app.domain.constraint_names import COMMENT_BODY_LENGTH_CHECK
from app.domain.exceptions import (
    DatabaseConstraintViolationError,
    InvalidCredentialsError,
    InvalidPasswordError,
    InvalidUsernameError,
    UsernameTakenError,
)
from app.domain.user import User
from tests.fakes.fake_clock import FakeClock
from tests.fakes.fake_password_hasher import HASH_PREFIX
from tests.fakes.in_memory_persistence import FakeUserRepository
from tests.unit.authentication_test_setup import (
    AuthenticationTestSetup,
    build_authentication_test_setup,
)


def build_setup(registration_time: datetime) -> AuthenticationTestSetup:
    return build_authentication_test_setup(
        clock=FakeClock(registration_time),
        refresh_token_lifetime=timedelta(days=7),
        refresh_tokens_to_generate=[],
    )


# --- registration: username rules (FR-A2) ---


@pytest.mark.parametrize(
    "accepted_username",
    ["a", "Z", "alice_01", "bob-the-builder", "A" * 20, "_-_-_"],
)
def test_register_user_accepts_usernames_that_follow_the_rules(accepted_username: str) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    user = setup.user_service.register_user(accepted_username, "long-enough-password")

    assert user.username == accepted_username


@pytest.mark.parametrize(
    "rejected_username",
    [
        "",
        "A" * 21,
        "has space",
        "dot.ted",
        "ünïcode",
        "emoji😀",
        "tab\tinside",
        "trailing-newline\n",
    ],
)
def test_register_user_rejects_usernames_that_break_the_rules(rejected_username: str) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    with pytest.raises(InvalidUsernameError):
        setup.user_service.register_user(rejected_username, "long-enough-password")

    assert setup.database.tables.users == {}


def test_register_user_stores_the_username_exactly_as_typed() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    setup.user_service.register_user("MiXeD_Case", "long-enough-password")

    assert [user.username for user in setup.database.tables.users.values()] == ["MiXeD_Case"]


@pytest.mark.parametrize("existing_username, new_username", [("Alice", "alice"), ("bob", "BOB")])
def test_register_user_rejects_a_username_taken_ignoring_case(
    existing_username: str, new_username: str
) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))
    setup.user_service.register_user(existing_username, "first-password")

    with pytest.raises(UsernameTakenError):
        setup.user_service.register_user(new_username, "second-password")

    assert [user.username for user in setup.database.tables.users.values()] == [existing_username]


def test_register_user_reports_username_taken_when_another_signup_wins_the_race(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))
    setup.user_service.register_user("alice", "first-password")
    # The racing signup's existence check ran before the other one committed, so it sees nobody.
    monkeypatch.setattr(FakeUserRepository, "find_user_by_username", lambda self, username: None)

    with pytest.raises(UsernameTakenError):
        setup.user_service.register_user("alice", "second-password")

    assert len(setup.database.tables.users) == 1


def test_register_user_does_not_hide_other_constraint_violations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    def refuse_for_another_reason(*arguments: object, **keyword_arguments: object) -> User:
        raise DatabaseConstraintViolationError("unexpected", COMMENT_BODY_LENGTH_CHECK)

    monkeypatch.setattr(FakeUserRepository, "add_user", refuse_for_another_reason)

    with pytest.raises(DatabaseConstraintViolationError) as raised:
        setup.user_service.register_user("alice", "long-enough-password")

    assert raised.value.constraint_name == COMMENT_BODY_LENGTH_CHECK


# --- registration: password rules (FR-A3) ---


@pytest.mark.parametrize(
    "accepted_password",
    ["12345678", "x" * 128, "pässwörd-with-ümlauts", "😀" * 8, "with spaces in it"],
)
def test_register_user_accepts_passwords_that_follow_the_rules(accepted_password: str) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    user = setup.user_service.register_user("alice", accepted_password)

    assert user.username == "alice"


@pytest.mark.parametrize(
    "rejected_password",
    [
        "",
        "1234567",
        "x" * 129,
        # Four emoji are 16 bytes but only 4 characters, and the spec counts characters.
        "😀" * 4,
        # A lone surrogate, which a JSON escape can produce, cannot be stored or hashed.
        "valid-length-\ud800",
    ],
)
def test_register_user_rejects_passwords_that_break_the_rules(rejected_password: str) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    with pytest.raises(InvalidPasswordError):
        setup.user_service.register_user("alice", rejected_password)

    assert setup.database.tables.users == {}


def test_register_user_stores_a_hash_and_never_the_password() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    user = setup.user_service.register_user("alice", "my-secret-password")

    assert user.password_hash == HASH_PREFIX + "my-secret-password"
    assert user.password_hash != "my-secret-password"


def test_register_user_records_the_creation_time() -> None:
    registration_time = datetime(2026, 10, 5, 9, 30, tzinfo=UTC)
    setup = build_setup(registration_time)

    user = setup.user_service.register_user("alice", "long-enough-password")

    assert user.created_at == registration_time


# --- authentication (FR-A4) ---


def test_authenticate_user_returns_the_user_for_the_right_password() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))
    registered_user = setup.user_service.register_user("alice", "right-password")

    authenticated_user = setup.user_service.authenticate_user("alice", "right-password")

    assert authenticated_user == registered_user


def test_authenticate_user_matches_the_username_ignoring_case_and_returns_it_as_stored() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))
    setup.user_service.register_user("Alice", "right-password")

    authenticated_user = setup.user_service.authenticate_user("aLICE", "right-password")

    assert authenticated_user.username == "Alice"


def test_wrong_password_and_unknown_username_raise_identical_errors() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))
    setup.user_service.register_user("alice", "right-password")

    with pytest.raises(InvalidCredentialsError) as wrong_password:
        setup.user_service.authenticate_user("alice", "wrong-password")
    with pytest.raises(InvalidCredentialsError) as unknown_username:
        setup.user_service.authenticate_user("nobody", "wrong-password")

    assert wrong_password.value.error_code == unknown_username.value.error_code
    assert wrong_password.value.message == unknown_username.value.message
    assert wrong_password.value.details == unknown_username.value.details


def test_unknown_username_still_costs_a_password_verification() -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    with pytest.raises(InvalidCredentialsError):
        setup.user_service.authenticate_user("nobody", "some-password")

    # Without this verification, an unknown user would be answered faster than a wrong
    # password, which would reveal which usernames exist.
    assert setup.password_hasher.verified_passwords == ["some-password"]


@pytest.mark.parametrize("impossible_username", ["", "A" * 21, "has space", "nul\x00byte"])
def test_authenticate_user_treats_a_username_that_cannot_exist_as_unknown(
    impossible_username: str,
) -> None:
    setup = build_setup(datetime(2026, 10, 5, 9, 30, tzinfo=UTC))

    with pytest.raises(InvalidCredentialsError):
        setup.user_service.authenticate_user(impossible_username, "some-password")
