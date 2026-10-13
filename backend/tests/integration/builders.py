"""Small helpers that create prerequisite rows, so each test states only what it is about."""

from datetime import UTC, datetime, timedelta

from app.domain.comment import Comment
from app.domain.document import Document
from app.domain.user import User
from app.repositories.unit_of_work import UnitOfWork

FIXED_TIME = datetime(2026, 10, 5, 9, 30, tzinfo=UTC)
ONE_MINUTE = timedelta(minutes=1)


def add_user(unit_of_work: UnitOfWork, username: str = "alice") -> User:
    return unit_of_work.users.add_user(
        username=username, password_hash="hash-of-" + username, created_at=FIXED_TIME
    )


def add_document(
    unit_of_work: UnitOfWork,
    owner: User,
    title: str = "notes.txt",
    content: str = "Hello, world!",
    created_at: datetime = FIXED_TIME,
) -> Document:
    document = unit_of_work.documents.add_document(owner.user_id, title, created_at)
    unit_of_work.document_contents.add_content(document.document_id, content)
    return document


def add_comment(
    unit_of_work: UnitOfWork,
    document: Document,
    author: User,
    body: str = "A comment",
    start_offset: int = 0,
    end_offset: int = 5,
    selected_text: str = "Hello",
    created_at: datetime = FIXED_TIME,
) -> Comment:
    """Registers the author as a participant first if this is their first comment."""
    participants = unit_of_work.document_participants
    if participants.find_participant(document.document_id, author.user_id) is None:
        highest_number = participants.find_highest_participant_number(document.document_id) or 0
        participants.add_participant(
            document.document_id, author.user_id, highest_number + 1, created_at
        )
    return unit_of_work.comments.add_comment(
        document_id=document.document_id,
        author_id=author.user_id,
        start_offset=start_offset,
        end_offset=end_offset,
        selected_text=selected_text,
        body=body,
        created_at=created_at,
    )
