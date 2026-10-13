from app.repositories.unit_of_work import UnitOfWork
from tests.integration.builders import FIXED_TIME, add_user


def test_added_user_is_returned_with_generated_id(unit_of_work: UnitOfWork) -> None:
    user = unit_of_work.users.add_user("Alice", "argon2-hash", FIXED_TIME)

    assert user.user_id > 0
    assert (user.username, user.password_hash, user.created_at) == (
        "Alice",
        "argon2-hash",
        FIXED_TIME,
    )


def test_user_can_be_found_by_id(unit_of_work: UnitOfWork) -> None:
    user = add_user(unit_of_work)

    assert unit_of_work.users.find_user_by_id(user.user_id) == user


def test_unknown_user_id_finds_nothing(unit_of_work: UnitOfWork) -> None:
    assert unit_of_work.users.find_user_by_id(999_999) is None


def test_username_lookup_ignores_case_and_keeps_the_stored_spelling(
    unit_of_work: UnitOfWork,
) -> None:
    user = add_user(unit_of_work, "Alice")

    found_user = unit_of_work.users.find_user_by_username("aLiCe")

    assert found_user == user
    assert found_user is not None and found_user.username == "Alice"


def test_unknown_username_finds_nothing(unit_of_work: UnitOfWork) -> None:
    assert unit_of_work.users.find_user_by_username("nobody") is None
