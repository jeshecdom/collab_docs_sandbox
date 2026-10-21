from collections.abc import Sequence

from app.domain.comment import Comment
from app.domain.comment_author import CommentAuthor
from app.domain.comment_view import CommentView
from app.domain.exceptions import DocumentNotFoundError
from app.repositories.unit_of_work import UnitOfWork
from app.services.user_summary_lookup import require_user_summaries


class CommentViewBuilder:
    """Adds to comments of one document what clients show with them: the author's name and
    participant number, and the name of whoever edited the comment last."""

    def build_comment_views(
        self, unit_of_work: UnitOfWork, document_id: int, comments: Sequence[Comment]
    ) -> list[CommentView]:
        """Keeps the order of `comments`, using one query for the users and one for the
        participants however many comments there are."""
        author_ids = {comment.author_id for comment in comments}
        editor_ids = {
            comment.last_edited_by for comment in comments if comment.last_edited_by is not None
        }
        users_by_id = require_user_summaries(unit_of_work, author_ids | editor_ids)
        participants_by_user_id = unit_of_work.document_participants.find_participants_by_user_ids(
            document_id, author_ids
        )
        # The query returns only participants among `author_ids`, so the result can never hold
        # other users and comparing the counts is enough to know that every author is there.
        if len(participants_by_user_id) != len(author_ids):
            # A participant row is created together with its author's first comment and only
            # leaves with the document (FR-C7), so a missing one means the document was
            # deleted after the comments were read.
            raise DocumentNotFoundError("This document doesn't exist or you don't have access.")

        # Users cannot be deleted in this version, so the foreign keys of the database
        # guarantee that `users_by_id` holds every id in `author_ids | editor_ids`, and the
        # lookups below cannot fail. Revisit this when users can be deleted: a comment may then
        # refer to a user who no longer exists.
        return [
            CommentView(
                comment_id=comment.comment_id,
                document_id=comment.document_id,
                author=CommentAuthor(
                    user_id=comment.author_id,
                    username=users_by_id[comment.author_id].username,
                    participant_number=participants_by_user_id[
                        comment.author_id
                    ].participant_number,
                ),
                start_offset=comment.start_offset,
                end_offset=comment.end_offset,
                selected_text=comment.selected_text,
                body=comment.body,
                created_at=comment.created_at,
                last_edited_at=comment.last_edited_at,
                last_edited_by=(
                    None if comment.last_edited_by is None else users_by_id[comment.last_edited_by]
                ),
            )
            for comment in comments
        ]
