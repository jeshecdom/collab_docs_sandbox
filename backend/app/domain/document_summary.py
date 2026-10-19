from dataclasses import dataclass
from datetime import datetime

from app.domain.user_summary import UserSummary


@dataclass(frozen=True)
class DocumentSummary:
    """A document as listed on the welcome page: its row plus the owner and the comment count."""

    document_id: int
    title: str
    owner: UserSummary
    created_at: datetime
    comment_count: int
