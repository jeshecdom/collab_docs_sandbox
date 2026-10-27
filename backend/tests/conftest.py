"""Shared fixtures. Tests that need PostgreSQL use a separate, disposable database."""

import asyncio
import os
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from alembic import command
from dotenv import load_dotenv
from flask import Flask
from flask.testing import FlaskClient
from psycopg import sql
from sqlalchemy import Engine

from app.repositories.sqlalchemy_persistence.database_engine import create_database_engine
from app.repositories.sqlalchemy_persistence.sqlalchemy_unit_of_work import (
    SqlAlchemyUnitOfWorkFactory,
)
from app.repositories.unit_of_work import UnitOfWorkFactory
from app.rest_api import create_app
from app.settings import Settings
from tests.database_helpers import (
    build_alembic_config,
    drop_database,
    recreate_empty_database,
    to_libpq_conninfo,
    with_database_name_suffix,
)

# Searches upward from the working directory, so the repository's .env is found
# whether pytest runs from the repository root or from backend/.
load_dotenv()

# Tables that survive between tests because they describe the schema, not test data.
_PRESERVED_TABLE_NAMES = ("alembic_version",)
_MIGRATION_DATABASE_SUFFIX = "_migration"
# At least 32 bytes, which HS256 needs for the signing key to count as strong.
TEST_JWT_SECRET_KEY = "test-only-secret-key-of-at-least-32-bytes"


@pytest.fixture
def anyio_backend() -> tuple[str, dict[str, Any]]:
    """Runs async tests on asyncio with a selector-based event loop.

    psycopg's asynchronous connections refuse the `ProactorEventLoop` that asyncio uses by
    default on Windows. On other systems this is the loop asyncio would pick anyway.
    """
    return "asyncio", {"loop_factory": asyncio.SelectorEventLoop}


@pytest.fixture(scope="session")
def test_database_url() -> Iterator[str]:
    """An empty, unmigrated database for the whole run, dropped afterwards."""
    database_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not database_url:
        pytest.fail("TEST_DATABASE_URL is not set; copy .env.example to .env.")

    recreate_empty_database(database_url)
    yield database_url
    drop_database(database_url)


@pytest.fixture(scope="session")
def migrated_database_url(test_database_url: str) -> str:
    """The test database brought to the latest schema once, as the real deployment does."""
    command.upgrade(build_alembic_config(test_database_url), "head")
    return test_database_url


@pytest.fixture
def clean_database_url(migrated_database_url: str) -> str:
    """The migrated database with every table emptied, so tests never see each other's data."""
    with psycopg.connect(to_libpq_conninfo(migrated_database_url), autocommit=True) as connection:
        table_names = [
            row[0]
            for row in connection.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            )
            if row[0] not in _PRESERVED_TABLE_NAMES
        ]
        if table_names:
            quoted_table_names = sql.SQL(", ").join(sql.Identifier(name) for name in table_names)
            connection.execute(
                sql.SQL("TRUNCATE {} RESTART IDENTITY CASCADE").format(quoted_table_names)
            )
    return migrated_database_url


@pytest.fixture
def migration_test_database_url(test_database_url: str) -> Iterator[str]:
    """A separate empty database, so migration tests never disturb the shared one."""
    database_url = with_database_name_suffix(test_database_url, _MIGRATION_DATABASE_SUFFIX)
    recreate_empty_database(database_url)
    yield database_url
    drop_database(database_url)


@pytest.fixture
def database_engine(clean_database_url: str) -> Iterator[Engine]:
    engine = create_database_engine(clean_database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def unit_of_work_factory(database_engine: Engine) -> UnitOfWorkFactory:
    return SqlAlchemyUnitOfWorkFactory(database_engine)


def build_settings_for_database(database_url: str) -> Settings:
    """The settings of a test that runs an application against the real test database."""
    return Settings.from_environment(
        {
            "DATABASE_URL": database_url,
            "JWT_SECRET_KEY": TEST_JWT_SECRET_KEY,
            "REFRESH_COOKIE_SECURE": "true",
        }
    )


@pytest.fixture
def test_settings() -> Settings:
    # Placeholder URL: tests that need a real database use `clean_database_url` instead.
    return Settings.from_environment(
        {
            "DATABASE_URL": "postgresql+psycopg://unused/unused",
            "JWT_SECRET_KEY": TEST_JWT_SECRET_KEY,
        }
    )


@pytest.fixture
def flask_app(test_settings: Settings) -> Flask:
    return create_app(test_settings)


@pytest.fixture
def api_client(flask_app: Flask) -> FlaskClient:
    return flask_app.test_client()
