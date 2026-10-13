import pytest

from app.repositories.unit_of_work import UnitOfWorkFactory
from tests.integration.builders import add_user


def _username_exists(unit_of_work_factory: UnitOfWorkFactory, username: str) -> bool:
    with unit_of_work_factory.create_unit_of_work() as reader:
        return reader.users.find_user_by_username(username) is not None


def test_committed_changes_are_visible_to_later_transactions(
    unit_of_work_factory: UnitOfWorkFactory,
) -> None:
    with unit_of_work_factory.create_unit_of_work() as writer:
        add_user(writer, "alice")
        writer.commit()

    assert _username_exists(unit_of_work_factory, "alice")


def test_leaving_the_block_without_commit_rolls_back(
    unit_of_work_factory: UnitOfWorkFactory,
) -> None:
    with unit_of_work_factory.create_unit_of_work() as writer:
        add_user(writer, "alice")

    assert not _username_exists(unit_of_work_factory, "alice")


def test_an_exception_rolls_back_uncommitted_changes_and_propagates(
    unit_of_work_factory: UnitOfWorkFactory,
) -> None:
    with pytest.raises(ZeroDivisionError), unit_of_work_factory.create_unit_of_work() as writer:
        add_user(writer, "alice")
        1 / 0  # noqa: B018

    assert not _username_exists(unit_of_work_factory, "alice")


def test_commit_outside_a_with_block_is_rejected(unit_of_work_factory: UnitOfWorkFactory) -> None:
    with pytest.raises(RuntimeError):
        unit_of_work_factory.create_unit_of_work().commit()
