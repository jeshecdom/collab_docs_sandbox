from dataclasses import dataclass
from datetime import datetime

from app.domain.comment_author import CommentAuthor
from app.domain.user_summary import UserSummary


@dataclass(frozen=True)
class CommentView:
    """A comment together with the information of other tables that clients show with it."""

    comment_id: int
    document_id: int
    author: CommentAuthor
    # Offsets are Unicode code points, end-exclusive, on LF-normalized text.
    start_offset: int
    end_offset: int
    selected_text: str
    body: str
    created_at: datetime
    last_edited_at: datetime | None
    last_edited_by: UserSummary | None
