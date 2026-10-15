"""Fake repositories and unit of work holding everything in memory.

Only the tables used by the services tested so far exist. A later milestone adds the others
here, and a service that touches a missing repository fails with an AttributeError.
"""

import copy
from dataclasses import dataclass, field, replace
from datetime import datetime
from types import TracebackType
from typing import Self

from app.domain.constraint_names import (
    REFRESH_TOKENS_HASH_UNIQUE,
    USERNAME_UNIQUE_IGNORING_CASE_INDEX,
)
from app.domain.exceptions import DatabaseConstraintViolationError
from app.domain.refresh_token import RefreshToken
from app.domain.user import User
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.unit_of_work import UnitOfWork, UnitOfWorkFactory
from app.repositories.user_repository import UserRepository


@dataclass
class InMemoryTables:
    users: dict[int, User] = field(default_factory=dict)
    refresh_tokens: dict[int, RefreshToken] = field(default_factory=dict)
    last_user_id: int = 0
    last_refresh_token_id: int = 0


class FakeUserRepository(UserRepository):
    def __init__(self, tables: InMemoryTables) -> None:
        self._tables = tables

    def add_user(self, username: str, password_hash: str, created_at: datetime) -> User:
        # Looks at the table directly, as the database's unique index does, so a test can make
        # find_user_by_username blind to simulate a concurrent signup.
        if any(user.username.lower() == username.lower() for user in self._tables.users.values()):
            raise DatabaseConstraintViolationError(
                "duplicate username", USERNAME_UNIQUE_IGNORING_CASE_INDEX
            )
        self._tables.last_user_id += 1
        user = User(self._tables.last_user_id, username, password_hash, created_at)
        self._tables.users[user.user_id] = user
        return user

    def find_user_by_id(self, user_id: int) -> User | None:
        return self._tables.users.get(user_id)

    def find_user_by_username(self, username: str) -> User | None:
        for user in self._tables.users.values():
            if user.username.lower() == username.lower():
                return user
        return None


class FakeRefreshTokenRepository(RefreshTokenRepository):
    def __init__(self, tables: InMemoryTables) -> None:
        self._tables = tables

    def add_refresh_token(
        self, user_id: int, token_hash: str, created_at: datetime, expires_at: datetime
    ) -> RefreshToken:
        if any(token.token_hash == token_hash for token in self._tables.refresh_tokens.values()):
            raise DatabaseConstraintViolationError("duplicate token", REFRESH_TOKENS_HASH_UNIQUE)
        self._tables.last_refresh_token_id += 1
        refresh_token = RefreshToken(
            refresh_token_id=self._tables.last_refresh_token_id,
            user_id=user_id,
            token_hash=token_hash,
            created_at=created_at,
            expires_at=expires_at,
            revoked_at=None,
        )
        self._tables.refresh_tokens[refresh_token.refresh_token_id] = refresh_token
        return refresh_token

    def find_refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None:
        for refresh_token in self._tables.refresh_tokens.values():
            if refresh_token.token_hash == token_hash:
                return refresh_token
        return None

    def revoke_refresh_token(self, refresh_token_id: int, revoked_at: datetime) -> bool:
        refresh_token = self._tables.refresh_tokens.get(refresh_token_id)
        if refresh_token is None or refresh_token.revoked_at is not None:
            return False
        self._tables.refresh_tokens[refresh_token_id] = replace(
            refresh_token, revoked_at=revoked_at
        )
        return True

    def delete_expired_refresh_tokens_of_user(self, user_id: int, now: datetime) -> int:
        expired_ids = [
            refresh_token.refresh_token_id
            for refresh_token in self._tables.refresh_tokens.values()
            if refresh_token.user_id == user_id and refresh_token.expires_at < now
        ]
        for refresh_token_id in expired_ids:
            del self._tables.refresh_tokens[refresh_token_id]
        return len(expired_ids)


class FakeUnitOfWork(UnitOfWork):
    """Works on a copy of the tables that replaces the originals only on commit, like a real
    transaction, so tests can tell whether a service rolled back."""

    def __init__(self, committed_tables: "InMemoryDatabase") -> None:
        self._database = committed_tables
        self._working_tables = InMemoryTables()

    def __enter__(self) -> Self:
        self._working_tables = copy.deepcopy(self._database.tables)
        self.users = FakeUserRepository(self._working_tables)
        self.refresh_tokens = FakeRefreshTokenRepository(self._working_tables)
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None

    def commit(self) -> None:
        self._database.tables = self._working_tables


class InMemoryDatabase(UnitOfWorkFactory):
    """The committed state, and the factory of units of work over it."""

    def __init__(self) -> None:
        self.tables = InMemoryTables()

    def create_unit_of_work(self) -> UnitOfWork:
        return FakeUnitOfWork(self)
