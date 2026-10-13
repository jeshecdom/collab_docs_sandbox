import psycopg

from tests.database_helpers import to_libpq_conninfo

EXPECTED_TABLE_NAMES = {
    "users",
    "documents",
    "document_contents",
    "document_shares",
    "document_participants",
    "comments",
    "refresh_tokens",
}


def test_clean_database_has_the_schema_and_no_rows(clean_database_url: str) -> None:
    with psycopg.connect(to_libpq_conninfo(clean_database_url)) as connection:
        table_names = {
            row[0]
            for row in connection.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
                " AND tablename <> 'alembic_version'"
            )
        }
        row_counts = [
            connection.execute(f"SELECT count(*) FROM {table_name}").fetchone()
            for table_name in sorted(table_names)
        ]

    assert table_names == EXPECTED_TABLE_NAMES
    assert row_counts == [(0,)] * len(EXPECTED_TABLE_NAMES)
