from collections.abc import Collection
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.user import User
from app.repositories.sqlalchemy_persistence.database_errors import (
    translating_constraint_violations,
)
from app.repositories.sqlalchemy_persistence.identifier_limits import (
    are_possible_identifiers,
)
from app.repositories.sqlalchemy_persistence.orm_models import UserRecord
from app.repositories.user_repository import UserRepository


class SqlAlchemyUserRepository(UserRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_user(self, username: str, password_hash: str, created_at: datetime) -> User:
        record = UserRecord(username=username, password_hash=password_hash, created_at=created_at)
        with translating_constraint_violations():
            self._session.add(record)
            self._session.flush()
        return _to_domain(record)

    def find_user_by_id(self, user_id: int) -> User | None:
        if not are_possible_identifiers(user_id):
            return None
        record = self._session.get(UserRecord, user_id, populate_existing=True)
        return _to_domain(record) if record else None

    def find_users_by_ids(self, user_ids: Collection[int]) -> dict[int, User]:
        possible_user_ids = [user_id for user_id in user_ids if are_possible_identifiers(user_id)]
        if not possible_user_ids:
            return {}
        # Selects the users whose id is among the given ones, one row per user found.
        statement = select(UserRecord).where(UserRecord.user_id.in_(possible_user_ids))
        users = [_to_domain(record) for record in self._session.scalars(statement)]
        return {user.user_id: user for user in users}

    def find_user_by_username(self, username: str) -> User | None:
        statement = select(UserRecord).where(
            func.lower(UserRecord.username) == func.lower(username)
        )
        record = self._session.scalar(statement)
        return _to_domain(record) if record else None


def _to_domain(record: UserRecord) -> User:
    return User(
        user_id=record.user_id,
        username=record.username,
        password_hash=record.password_hash,
        created_at=record.created_at,
    )
