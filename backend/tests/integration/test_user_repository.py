import pytest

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


def test_several_users_are_found_by_id_in_one_call(unit_of_work: UnitOfWork) -> None:
    alice = add_user(unit_of_work, "alice")
    bob = add_user(unit_of_work, "bob")
    add_user(unit_of_work, "carol")

    users = unit_of_work.users.find_users_by_ids([alice.user_id, bob.user_id])

    assert users == {alice.user_id: alice, bob.user_id: bob}


def test_ids_that_match_no_user_are_absent_from_the_result(unit_of_work: UnitOfWork) -> None:
    alice = add_user(unit_of_work, "alice")
    missing_user_id = alice.user_id + 1000

    users = unit_of_work.users.find_users_by_ids([alice.user_id, missing_user_id])

    assert users == {alice.user_id: alice}


def test_repeated_ids_give_one_entry(unit_of_work: UnitOfWork) -> None:
    alice = add_user(unit_of_work, "alice")

    users = unit_of_work.users.find_users_by_ids([alice.user_id, alice.user_id])

    assert users == {alice.user_id: alice}


def test_asking_for_no_ids_gives_an_empty_result(unit_of_work: UnitOfWork) -> None:
    add_user(unit_of_work, "alice")

    assert unit_of_work.users.find_users_by_ids([]) == {}


@pytest.mark.parametrize("impossible_id", [0, -1, 2**63, 2**70])
def test_impossible_ids_are_ignored_when_finding_users(
    unit_of_work: UnitOfWork, impossible_id: int
) -> None:
    alice = add_user(unit_of_work, "alice")

    assert unit_of_work.users.find_users_by_ids([impossible_id, alice.user_id]) == {
        alice.user_id: alice
    }
    assert unit_of_work.users.find_users_by_ids([impossible_id]) == {}
