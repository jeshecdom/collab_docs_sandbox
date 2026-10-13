from collections.abc import Generator
from contextlib import contextmanager

import psycopg
from sqlalchemy.exc import DataError, IntegrityError

from app.domain.exceptions import DatabaseConstraintViolationError


@contextmanager
def translating_constraint_violations() -> Generator[None]:
    """Turns SQLAlchemy's constraint errors into the domain exception.

    Services must not import SQLAlchemy, so this is what keeps its exceptions from crossing
    the repository boundary. It does not recover the transaction: the caller rolls back.
    DataError is included because an over-long VARCHAR is reported as one, not as an
    IntegrityError.
    """
    try:
        yield
    except (IntegrityError, DataError) as error:
        raise DatabaseConstraintViolationError(
            _describe(error), _constraint_name_of(error)
        ) from error


def _constraint_name_of(error: IntegrityError | DataError) -> str | None:
    original_error = error.orig
    if isinstance(original_error, psycopg.Error):
        return original_error.diag.constraint_name
    return None


def _describe(error: IntegrityError | DataError) -> str:
    # Only the primary message and the constraint name are used. The detail text of a failed
    # CHECK contains the whole rejected row, which may include a password hash.
    original_error = error.orig
    if isinstance(original_error, psycopg.Error):
        primary_message = original_error.diag.message_primary or "constraint violated"
        constraint_name = original_error.diag.constraint_name
        if constraint_name:
            return f"{primary_message} (constraint: {constraint_name})"
        return primary_message
    return "constraint violated"
