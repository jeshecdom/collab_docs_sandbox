from collections.abc import Iterator

import pytest

from app.repositories.unit_of_work import UnitOfWork, UnitOfWorkFactory


@pytest.fixture
def unit_of_work(unit_of_work_factory: UnitOfWorkFactory) -> Iterator[UnitOfWork]:
    """An open unit of work that is rolled back afterwards unless the test commits."""
    with unit_of_work_factory.create_unit_of_work() as opened_unit_of_work:
        yield opened_unit_of_work
