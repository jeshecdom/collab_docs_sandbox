from abc import ABC, abstractmethod
from datetime import datetime

from app.domain.refresh_token import RefreshToken


class RefreshTokenRepository(ABC):
    """Simple operations on the refresh_tokens table, with no business rules.

    Services decide whether a change is allowed before calling. The database constraints are
    only a safety net: a violated one raises DatabaseConstraintViolationError, after which
    the transaction must be rolled back and not reused.
    """

    @abstractmethod
    def add_refresh_token(
        self, user_id: int, token_hash: str, created_at: datetime, expires_at: datetime
    ) -> RefreshToken: ...

    @abstractmethod
    def find_refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None: ...

    @abstractmethod
    def revoke_refresh_token(self, refresh_token_id: int, revoked_at: datetime) -> bool:
        """Sets revoked_at only if it is still empty, in one atomic statement.

        Returns True only if this call revoked the token. False means it was already revoked
        (or missing), which tells two concurrent refresh requests that present the same token
        apart: only one wins.
        """

    @abstractmethod
    def delete_expired_refresh_tokens_of_user(self, user_id: int, now: datetime) -> int:
        """Returns how many tokens were deleted."""
