from sqlalchemy import Engine, create_engine


def create_database_engine(database_url: str) -> Engine:
    """Creating an engine opens no connection, so the app starts even if the database is down."""
    # pool_pre_ping replaces connections the server closed, e.g. after a database restart.
    return create_engine(database_url, pool_pre_ping=True)
