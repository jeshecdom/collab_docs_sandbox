from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.domain.refresh_token import RefreshToken
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.sqlalchemy_persistence.database_errors import (
    translating_constraint_violations,
)
from app.repositories.sqlalchemy_persistence.orm_models import RefreshTokenRecord


class SqlAlchemyRefreshTokenRepository(RefreshTokenRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_refresh_token(
        self, user_id: int, token_hash: str, created_at: datetime, expires_at: datetime
    ) -> RefreshToken:
        record = RefreshTokenRecord(
            user_id=user_id,
            token_hash=token_hash,
            created_at=created_at,
            expires_at=expires_at,
            revoked_at=None,
        )
        with translating_constraint_violations():
            self._session.add(record)
            self._session.flush()
        return _to_domain(record)

    def find_refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None:
        statement = (
            select(RefreshTokenRecord)
            .where(RefreshTokenRecord.token_hash == token_hash)
            # Revocation is a bulk UPDATE that bypasses the session, so reload fresh values.
            .execution_options(populate_existing=True)
        )
        record = self._session.scalar(statement)
        return _to_domain(record) if record else None

    def revoke_refresh_token(self, refresh_token_id: int, revoked_at: datetime) -> bool:
        statement = (
            update(RefreshTokenRecord)
            .where(
                RefreshTokenRecord.refresh_token_id == refresh_token_id,
                RefreshTokenRecord.revoked_at.is_(None),
            )
            .values(revoked_at=revoked_at)
            .returning(RefreshTokenRecord.refresh_token_id)
        )
        return self._session.execute(statement).first() is not None

    def delete_expired_refresh_tokens_of_user(self, user_id: int, now: datetime) -> int:
        statement = (
            delete(RefreshTokenRecord)
            .where(RefreshTokenRecord.user_id == user_id, RefreshTokenRecord.expires_at < now)
            .returning(RefreshTokenRecord.refresh_token_id)
        )
        return len(self._session.execute(statement).all())


def _to_domain(record: RefreshTokenRecord) -> RefreshToken:
    return RefreshToken(
        refresh_token_id=record.refresh_token_id,
        user_id=record.user_id,
        token_hash=record.token_hash,
        created_at=record.created_at,
        expires_at=record.expires_at,
        revoked_at=record.revoked_at,
    )
