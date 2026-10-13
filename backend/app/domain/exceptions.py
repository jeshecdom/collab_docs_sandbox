"""Exceptions that cross the repository boundary."""


class DatabaseConstraintViolationError(Exception):
    """The database refused a change because it violates one of its constraints.

    Constraints are a safety net: services decide whether a change is allowed before calling
    a repository, so this normally signals a bug. The exception that remains useful to
    services is the race between two requests, for example two signups with the same username
    that both passed the service's check; `constraint_name` tells them which rule fired.

    PostgreSQL aborts the whole transaction when a statement fails, so after this exception
    the unit of work must be rolled back and not reused.
    """

    def __init__(self, message: str, constraint_name: str | None) -> None:
        super().__init__(message)
        # None when the failure has no constraint, such as a value too long for its column type.
        self.constraint_name = constraint_name
