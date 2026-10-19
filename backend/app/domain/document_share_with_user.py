from dataclasses import dataclass
from datetime import datetime

from app.domain.user_summary import UserSummary


@dataclass(frozen=True)
class DocumentShareWithUser:
    """A share together with the collaborator it grants access to."""

    user: UserSummary
    shared_at: datetime
