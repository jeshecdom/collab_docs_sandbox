from app.repositories.sqlalchemy_persistence.database_engine import to_libpq_connection_string


def test_the_driver_suffix_of_the_sqlalchemy_url_is_removed() -> None:
    sqlalchemy_url = "postgresql+psycopg://alice:secret@db.example:5433/documents"

    assert to_libpq_connection_string(sqlalchemy_url) == (
        "postgresql://alice:secret@db.example:5433/documents"
    )


def test_a_password_with_special_characters_stays_encoded() -> None:
    sqlalchemy_url = "postgresql+psycopg://alice:p%40ss%2Fword@db.example/documents"

    assert to_libpq_connection_string(sqlalchemy_url) == (
        "postgresql://alice:p%40ss%2Fword@db.example/documents"
    )
