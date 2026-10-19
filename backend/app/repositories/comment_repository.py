from abc import ABC, abstractmethod
from collections.abc import Collection
from datetime import datetime

from app.domain.comment import Comment


class CommentRepository(ABC):
    """Simple operations on the comments table, with no business rules.

    Whether a range is valid, whether the author may comment, or who may edit is decided by
    services before calling. The database constraints are only a safety net: a violated one
    raises DatabaseConstraintViolationError, after which the transaction must be rolled back
    and not reused.
    """

    @abstractmethod
    def add_comment(
        self,
        document_id: int,
        author_id: int,
        start_offset: int,
        end_offset: int,
        selected_text: str,
        body: str,
        created_at: datetime,
    ) -> Comment: ...

    @abstractmethod
    def find_comment_by_id(self, comment_id: int) -> Comment | None: ...

    @abstractmethod
    def list_comments_of_document(self, document_id: int) -> list[Comment]:
        """Oldest first."""

    @abstractmethod
    def count_comments_by_document(self, document_ids: Collection[int]) -> dict[int, int]:
        """How many comments each of the given documents has.

        Documents without comments are absent from the result, so callers read it with a
        default of zero.
        """

    @abstractmethod
    def update_comment_body(
        self, comment_id: int, body: str, edited_at: datetime, edited_by_id: int
    ) -> Comment | None:
        """Returns the updated comment, or None if it does not exist."""

    @abstractmethod
    def delete_comment(self, comment_id: int) -> bool:
        """Returns whether a comment was deleted."""
