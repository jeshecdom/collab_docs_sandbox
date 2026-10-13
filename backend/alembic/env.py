"""Alembic environment: runs migrations against the database named in DATABASE_URL."""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from app.repositories.sqlalchemy_persistence.orm_models import Base

try:
    # Development convenience only: python-dotenv is a dev dependency, so production
    # images skip this and rely on the real environment.
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

alembic_config = context.config
if alembic_config.config_file_name is not None:
    # Keep existing loggers so running migrations inside a test run does not silence them.
    fileConfig(alembic_config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _resolve_database_url() -> str:
    # Tests set the URL on the config to migrate their own database; otherwise use the environment.
    configured_url = alembic_config.get_main_option("sqlalchemy.url")
    database_url = configured_url or os.environ.get("DATABASE_URL", "")
    if not database_url:
        raise RuntimeError("DATABASE_URL is not set.")
    return database_url


def run_migrations_offline() -> None:
    context.configure(
        url=_resolve_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(_resolve_database_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
