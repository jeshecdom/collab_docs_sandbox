from sqlalchemy import Engine, create_engine
from sqlalchemy.engine import make_url


def create_database_engine(database_url: str) -> Engine:
    """Creating an engine opens no connection, so the app starts even if the database is down."""
    # pool_pre_ping replaces connections the server closed, e.g. after a database restart.
    return create_engine(database_url, pool_pre_ping=True)


def to_libpq_connection_string(database_url: str) -> str:
    """The same database as `database_url`, in the form psycopg accepts without SQLAlchemy.

    Code outside this package that needs a connection of its own, such as the thread that
    listens for notifications, receives this string and never imports SQLAlchemy.
    """
    # psycopg does not understand SQLAlchemy's "postgresql+psycopg" driver suffix.
    return make_url(database_url).set(drivername="postgresql").render_as_string(hide_password=False)
