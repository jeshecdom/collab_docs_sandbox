from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class Comment:
    """A comments row. Services build richer views (author name, participant number) from it."""

    comment_id: int
    document_id: int
    author_id: int
    # Offsets are Unicode code points, end-exclusive, on LF-normalized text.
    start_offset: int
    end_offset: int
    selected_text: str
    body: str
    created_at: datetime
    last_edited_at: datetime | None
    last_edited_by: int | None
