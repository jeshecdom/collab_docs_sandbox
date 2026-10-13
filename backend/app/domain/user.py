from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class User:
    user_id: int
    username: str
    password_hash: str
    created_at: datetime
