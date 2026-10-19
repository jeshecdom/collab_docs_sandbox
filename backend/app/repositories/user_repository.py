from abc import ABC, abstractmethod
from collections.abc import Collection
from datetime import datetime

from app.domain.user import User


class UserRepository(ABC):
    """Simple operations on the users table, with no business rules.

    Services decide whether a change is allowed before calling. The database constraints are
    only a safety net: a violated one raises DatabaseConstraintViolationError, after which
    the transaction must be rolled back and not reused.
    """

    @abstractmethod
    def add_user(self, username: str, password_hash: str, created_at: datetime) -> User: ...

    @abstractmethod
    def find_user_by_id(self, user_id: int) -> User | None: ...

    @abstractmethod
    def find_users_by_ids(self, user_ids: Collection[int]) -> dict[int, User]:
        """The users with the given ids, keyed by id.

        Ids that match no user are absent from the result, so callers compare its keys with
        what they asked for.
        """

    @abstractmethod
    def find_user_by_username(self, username: str) -> User | None:
        """Matches ignoring letter case, like the table's unique index on lower(username)."""
