from app.domain.comment import Comment
from app.domain.constants import COMMENT_BODY_MAX_LENGTH, COMMENT_BODY_MIN_LENGTH
from app.domain.exceptions import (
    CommentNotFoundError,
    InvalidCommentBodyError,
    InvalidRangeError,
    SelectionMismatchError,
)
from app.repositories.unit_of_work import UnitOfWork

# PostgreSQL text cannot hold NUL, although it is valid UTF-8.
_NUL = "\x00"


class CommentValidator:
    """The checks on the data of a comment request (FR-C2, FR-C3), kept apart from the service
    that orders them with the permission checks and the database changes.

    Offsets are Unicode code points, which is what Python's `len` and slicing count on a `str`.

    Compromise: `require_comment_of_document` reads from the caller's unit of work, like the
    checks of `DocumentAccessPolicy`, so the check and the action that follows it see the same
    snapshot of the database.
    """

    def require_range_inside_text(
        self, start_offset: int, end_offset: int, text_length: int
    ) -> None:
        if start_offset < 0 or start_offset >= end_offset or end_offset > text_length:
            raise InvalidRangeError(
                f"The range {start_offset}-{end_offset} must be non-empty and lie inside the "
                f"document, which has {text_length} characters."
            )

    def require_selection_to_match_text(
        self, content: str, start_offset: int, end_offset: int, selected_text: str
    ) -> None:
        if content[start_offset:end_offset] != selected_text:
            raise SelectionMismatchError("The selected text differs from the document text there.")

    def require_acceptable_body(self, body: str) -> None:
        """The length is that of the body as typed; trimming only decides whether anything
        is left. The body is stored as typed."""
        # len() counts Unicode code points, which is how the spec counts characters.
        if not COMMENT_BODY_MIN_LENGTH <= len(body) <= COMMENT_BODY_MAX_LENGTH:
            raise InvalidCommentBodyError(
                f"A comment must have between {COMMENT_BODY_MIN_LENGTH} and "
                f"{COMMENT_BODY_MAX_LENGTH} characters."
            )
        if not body.strip():
            raise InvalidCommentBodyError("A comment cannot consist only of whitespace.")
        if _NUL in body or not _can_be_encoded_as_utf8(body):
            # JSON escapes can produce a NUL or a lone surrogate, which the database cannot store.
            raise InvalidCommentBodyError("A comment cannot contain a NUL or an invalid character.")

    def require_comment_of_document(
        self, unit_of_work: UnitOfWork, document_id: int, comment_id: int
    ) -> Comment:
        comment = unit_of_work.comments.find_comment_by_id(comment_id)
        # A comment of another document is reported as missing, so the path cannot be used to
        # probe for comments of documents the caller may not see.
        if comment is None or comment.document_id != document_id:
            raise self.build_comment_not_found_error()
        return comment

    def build_comment_not_found_error(self) -> CommentNotFoundError:
        return CommentNotFoundError("This comment doesn't exist.")


def _can_be_encoded_as_utf8(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True
