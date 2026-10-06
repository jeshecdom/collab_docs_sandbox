"""Shared fixtures. Tests that need PostgreSQL use a separate, disposable database."""

import os
from collections.abc import Iterator

import psycopg
import pytest
from dotenv import load_dotenv
from flask import Flask
from flask.testing import FlaskClient
from psycopg import sql
from sqlalchemy.engine import URL, make_url

from app import create_app
from app.settings import Settings
from tests.database_helpers import to_libpq_conninfo

# Searches upward from the working directory, so the repository's .env is found
# whether pytest runs from the repository root or from backend/.
load_dotenv()

# Created once per run; the PostgreSQL maintenance database is where CREATE DATABASE must run.
_MAINTENANCE_DATABASE_NAME = "postgres"
# Tables that survive between tests because they describe the schema, not test data.
_PRESERVED_TABLE_NAMES = ("alembic_version",)


@pytest.fixture(scope="session")
def test_database_url() -> Iterator[str]:
    """Creates an empty test database for the whole run and drops it afterwards."""
    database_url = os.environ.get("TEST_DATABASE_URL", "").strip()
    if not database_url:
        pytest.fail("TEST_DATABASE_URL is not set; copy .env.example to .env.")

    parsed_url = make_url(database_url)
    test_database_name = parsed_url.database
    if not test_database_name:
        pytest.fail("TEST_DATABASE_URL must name a database.")

    with _connect_to_maintenance_database(parsed_url) as connection:
        _recreate_database(connection, test_database_name)
    yield database_url
    with _connect_to_maintenance_database(parsed_url) as connection:
        _drop_database(connection, test_database_name)


@pytest.fixture
def clean_database_url(test_database_url: str) -> str:
    """The test database with every table emptied, so tests never see each other's data."""
    with psycopg.connect(to_libpq_conninfo(test_database_url), autocommit=True) as connection:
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
    return test_database_url


@pytest.fixture
def test_settings() -> Settings:
    # Placeholder URL: tests that need a real database use `clean_database_url` instead.
    return Settings.from_environment(
        {"DATABASE_URL": "postgresql+psycopg://unused/unused", "JWT_SECRET_KEY": "test-only-secret"}
    )


@pytest.fixture
def flask_app(test_settings: Settings) -> Flask:
    return create_app(test_settings)


@pytest.fixture
def api_client(flask_app: Flask) -> FlaskClient:
    return flask_app.test_client()


def _connect_to_maintenance_database(
    test_database_parsed_url: URL,
) -> psycopg.Connection[tuple[object, ...]]:
    maintenance_url = test_database_parsed_url.set(database=_MAINTENANCE_DATABASE_NAME)
    return psycopg.connect(to_libpq_conninfo(maintenance_url), autocommit=True)


def _recreate_database(connection: psycopg.Connection[tuple[object, ...]], name: str) -> None:
    _drop_database(connection, name)
    connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))


def _drop_database(connection: psycopg.Connection[tuple[object, ...]], name: str) -> None:
    connection.execute(
        sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
    )
