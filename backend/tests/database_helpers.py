"""Helpers for turning the configured database URL into something psycopg understands."""

from sqlalchemy.engine import URL, make_url


def to_libpq_conninfo(sqlalchemy_url: str | URL) -> str:
    # psycopg does not understand SQLAlchemy's "postgresql+psycopg" driver suffix.
    parsed_url = make_url(sqlalchemy_url).set(drivername="postgresql")
    return parsed_url.render_as_string(hide_password=False)
