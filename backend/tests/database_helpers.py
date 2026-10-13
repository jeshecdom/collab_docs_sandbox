"""Helpers for creating, migrating and connecting to disposable PostgreSQL test databases."""

from pathlib import Path

import psycopg
from alembic.config import Config
from psycopg import sql
from sqlalchemy.engine import URL, make_url

BACKEND_DIRECTORY = Path(__file__).resolve().parent.parent
# CREATE and DROP DATABASE cannot run inside the database being created or dropped.
_MAINTENANCE_DATABASE_NAME = "postgres"


def to_libpq_conninfo(sqlalchemy_url: str | URL) -> str:
    # psycopg does not understand SQLAlchemy's "postgresql+psycopg" driver suffix.
    parsed_url = make_url(sqlalchemy_url).set(drivername="postgresql")
    return parsed_url.render_as_string(hide_password=False)


def build_alembic_config(database_url: str) -> Config:
    alembic_config = Config(str(BACKEND_DIRECTORY / "alembic.ini"))
    # Config values pass through configparser, where a literal "%" must be doubled.
    alembic_config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return alembic_config


def recreate_empty_database(database_url: str) -> None:
    database_name = _database_name_of(database_url)
    with _connect_to_maintenance_database(database_url) as connection:
        _drop(connection, database_name)
        connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database_name)))


def drop_database(database_url: str) -> None:
    with _connect_to_maintenance_database(database_url) as connection:
        _drop(connection, _database_name_of(database_url))


def with_database_name_suffix(database_url: str, suffix: str) -> str:
    parsed_url = make_url(database_url)
    return parsed_url.set(database=f"{_database_name_of(database_url)}{suffix}").render_as_string(
        hide_password=False
    )


def _database_name_of(database_url: str) -> str:
    database_name = make_url(database_url).database
    if not database_name:
        raise ValueError("The database URL must name a database.")
    return database_name


def _connect_to_maintenance_database(
    database_url: str,
) -> psycopg.Connection[tuple[object, ...]]:
    maintenance_url = make_url(database_url).set(database=_MAINTENANCE_DATABASE_NAME)
    return psycopg.connect(to_libpq_conninfo(maintenance_url), autocommit=True)


def _drop(connection: psycopg.Connection[tuple[object, ...]], database_name: str) -> None:
    connection.execute(
        sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(database_name))
    )
