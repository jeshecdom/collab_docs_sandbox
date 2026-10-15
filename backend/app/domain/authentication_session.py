from dataclasses import dataclass

from app.domain.user import User


@dataclass(frozen=True)
class AuthenticationSession:
    """What a successful signup, login or refresh hands back to the caller."""

    user: User
    access_token: str
    # The raw token, shown to the client once. Only its hash is stored.
    refresh_token: str
