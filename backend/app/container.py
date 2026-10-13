"""Composition root: the only module that chooses concrete implementations.

Services are added here as later milestones introduce them.
"""

from dataclasses import dataclass

from app.repositories.sqlalchemy_persistence.database_engine import create_database_engine
from app.repositories.sqlalchemy_persistence.sqlalchemy_unit_of_work import (
    SqlAlchemyUnitOfWorkFactory,
)
from app.repositories.unit_of_work import UnitOfWorkFactory
from app.settings import Settings


@dataclass(frozen=True)
class ApplicationContainer:
    settings: Settings
    unit_of_work_factory: UnitOfWorkFactory


def build_application_container(settings: Settings) -> ApplicationContainer:
    database_engine = create_database_engine(settings.database_url)
    return ApplicationContainer(
        settings=settings,
        unit_of_work_factory=SqlAlchemyUnitOfWorkFactory(database_engine),
    )
