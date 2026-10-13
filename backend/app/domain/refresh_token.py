from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class RefreshToken:
    refresh_token_id: int
    user_id: int
    # SHA-256 hex digest; the token itself is never stored.
    token_hash: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
