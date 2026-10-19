from collections.abc import Collection
from datetime import datetime

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.domain.comment import Comment
from app.repositories.comment_repository import CommentRepository
from app.repositories.sqlalchemy_persistence.database_errors import (
    translating_constraint_violations,
)
from app.repositories.sqlalchemy_persistence.identifier_limits import (
    are_possible_identifiers,
)
from app.repositories.sqlalchemy_persistence.orm_models import CommentRecord


class SqlAlchemyCommentRepository(CommentRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_comment(
        self,
        document_id: int,
        author_id: int,
        start_offset: int,
        end_offset: int,
        selected_text: str,
        body: str,
        created_at: datetime,
    ) -> Comment:
        record = CommentRecord(
            document_id=document_id,
            author_id=author_id,
            start_offset=start_offset,
            end_offset=end_offset,
            selected_text=selected_text,
            body=body,
            created_at=created_at,
        )
        with translating_constraint_violations():
            self._session.add(record)
            self._session.flush()
        return _to_domain(record)

    def find_comment_by_id(self, comment_id: int) -> Comment | None:
        if not are_possible_identifiers(comment_id):
            return None
        # populate_existing makes the lookup hit the database even if the object was loaded
        # earlier, because the bulk delete below bypasses the session's identity map.
        record = self._session.get(CommentRecord, comment_id, populate_existing=True)
        return _to_domain(record) if record else None

    def list_comments_of_document(self, document_id: int) -> list[Comment]:
        if not are_possible_identifiers(document_id):
            return []
        statement = (
            select(CommentRecord)
            .where(CommentRecord.document_id == document_id)
            .order_by(CommentRecord.created_at, CommentRecord.comment_id)
        )
        return [_to_domain(record) for record in self._session.scalars(statement)]

    def count_comments_by_document(self, document_ids: Collection[int]) -> dict[int, int]:
        possible_document_ids = [
            document_id for document_id in document_ids if are_possible_identifiers(document_id)
        ]
        if not possible_document_ids:
            return {}
        # Counts the comments of each of the given documents, one row per document that has at
        # least one comment.
        statement = (
            select(CommentRecord.document_id, func.count())
            .where(CommentRecord.document_id.in_(possible_document_ids))
            .group_by(CommentRecord.document_id)
        )
        return {document_id: count for document_id, count in self._session.execute(statement)}

    def update_comment_body(
        self, comment_id: int, body: str, edited_at: datetime, edited_by_id: int
    ) -> Comment | None:
        if not are_possible_identifiers(comment_id):
            return None
        record = self._session.get(CommentRecord, comment_id, populate_existing=True)
        if record is None:
            return None
        record.body = body
        record.last_edited_at = edited_at
        record.last_edited_by = edited_by_id
        with translating_constraint_violations():
            self._session.flush()
        return _to_domain(record)

    def delete_comment(self, comment_id: int) -> bool:
        if not are_possible_identifiers(comment_id):
            return False
        statement = (
            delete(CommentRecord)
            .where(CommentRecord.comment_id == comment_id)
            .returning(CommentRecord.comment_id)
        )
        return self._session.execute(statement).first() is not None


def _to_domain(record: CommentRecord) -> Comment:
    return Comment(
        comment_id=record.comment_id,
        document_id=record.document_id,
        author_id=record.author_id,
        start_offset=record.start_offset,
        end_offset=record.end_offset,
        selected_text=record.selected_text,
        body=record.body,
        created_at=record.created_at,
        last_edited_at=record.last_edited_at,
        last_edited_by=record.last_edited_by,
    )
