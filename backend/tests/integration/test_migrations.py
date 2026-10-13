from collections.abc import Iterator

import psycopg
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine

from app.repositories.sqlalchemy_persistence.orm_models import Base
from tests.database_helpers import build_alembic_config, to_libpq_conninfo
from tests.integration.test_database_fixture import EXPECTED_TABLE_NAMES


def _list_table_names(database_url: str) -> set[str]:
    with psycopg.connect(to_libpq_conninfo(database_url)) as connection:
        return {
            row[0]
            for row in connection.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                " AND tablename <> 'alembic_version'"
            )
        }


def test_upgrade_creates_all_tables_on_an_empty_database(migration_test_database_url: str) -> None:
    assert _list_table_names(migration_test_database_url) == set()

    command.upgrade(build_alembic_config(migration_test_database_url), "head")

    assert _list_table_names(migration_test_database_url) == EXPECTED_TABLE_NAMES


def test_downgrade_to_base_removes_all_tables(migration_test_database_url: str) -> None:
    alembic_config = build_alembic_config(migration_test_database_url)
    command.upgrade(alembic_config, "head")

    command.downgrade(alembic_config, "base")

    assert _list_table_names(migration_test_database_url) == set()


def test_schema_can_be_recreated_after_a_downgrade(migration_test_database_url: str) -> None:
    alembic_config = build_alembic_config(migration_test_database_url)
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")

    command.upgrade(alembic_config, "head")

    assert _list_table_names(migration_test_database_url) == EXPECTED_TABLE_NAMES


@pytest.fixture
def migrated_schema_differences(migration_test_database_url: str) -> Iterator[list[object]]:
    command.upgrade(build_alembic_config(migration_test_database_url), "head")
    engine = create_engine(migration_test_database_url)
    with engine.connect() as connection:
        yield compare_metadata(MigrationContext.configure(connection), Base.metadata)
    engine.dispose()


def test_migration_and_orm_models_describe_the_same_schema(
    migrated_schema_differences: list[object],
) -> None:
    # Hand-written migration versus ORM models: any difference means one of them drifted.
    assert migrated_schema_differences == []
