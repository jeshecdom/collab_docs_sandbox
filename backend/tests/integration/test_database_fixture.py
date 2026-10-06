import psycopg

from tests.database_helpers import to_libpq_conninfo


def test_clean_database_is_reachable_and_empty(clean_database_url: str) -> None:
    with psycopg.connect(to_libpq_conninfo(clean_database_url)) as connection:
        table_count = connection.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname = 'public'"
        ).fetchone()

    assert table_count == (0,)
