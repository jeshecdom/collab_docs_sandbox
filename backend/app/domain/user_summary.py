from dataclasses import dataclass


@dataclass(frozen=True)
class UserSummary:
    """The public part of a user: what other users may see (never the password hash)."""

    user_id: int
    username: str
