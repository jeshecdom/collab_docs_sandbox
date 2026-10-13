import re

import psycopg

from app.domain import constraint_names
from tests.database_helpers import to_libpq_conninfo

# Prefixes of our naming convention: primary key, foreign key, unique, check, plain index.
# PostgreSQL's own default names end in _pkey, _fkey, _key or _check and fail this pattern.
EXPLICIT_NAME_PATTERN = re.compile(r"^(pk|fk|uq|ck|ix)_[a-z_]+$")


def _constants_in_constraint_names_module() -> set[str]:
    return {
        value
        for name, value in vars(constraint_names).items()
        if name.isupper() and isinstance(value, str)
    }


def test_the_constants_list_exactly_the_constraints_and_indexes_of_the_migrated_database(
    clean_database_url: str,
) -> None:
    with psycopg.connect(to_libpq_conninfo(clean_database_url)) as connection:
        constraint_rows = connection.execute(
            "SELECT conname FROM pg_constraint c"
            " JOIN pg_namespace n ON n.oid = c.connamespace"
            " WHERE n.nspname = 'public' AND c.contype IN ('p', 'f', 'u', 'c')"
            " AND c.conrelid::regclass::text <> 'alembic_version'"
        ).fetchall()
        index_rows = connection.execute(
            "SELECT indexname FROM pg_indexes"
            " WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
        ).fetchall()

    # Indexes that back a constraint share its name, so the union has no duplicates.
    names_in_database = {row[0] for row in constraint_rows} | {row[0] for row in index_rows}
    assert names_in_database == _constants_in_constraint_names_module()


def test_every_name_follows_the_explicit_naming_convention() -> None:
    unconventional_names = [
        name
        for name in _constants_in_constraint_names_module()
        if not EXPLICIT_NAME_PATTERN.match(name)
    ]

    assert unconventional_names == []
