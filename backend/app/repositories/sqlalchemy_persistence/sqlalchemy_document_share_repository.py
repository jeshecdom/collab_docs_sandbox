from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.domain.document_share import DocumentShare
from app.repositories.document_share_repository import DocumentShareRepository
from app.repositories.sqlalchemy_persistence.database_errors import (
    translating_constraint_violations,
)
from app.repositories.sqlalchemy_persistence.identifier_limits import (
    are_possible_identifiers,
)
from app.repositories.sqlalchemy_persistence.orm_models import DocumentShareRecord


class SqlAlchemyDocumentShareRepository(DocumentShareRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_share(self, document_id: int, user_id: int, shared_at: datetime) -> DocumentShare:
        record = DocumentShareRecord(document_id=document_id, user_id=user_id, shared_at=shared_at)
        with translating_constraint_violations():
            self._session.add(record)
            self._session.flush()
        return _to_domain(record)

    def find_share(self, document_id: int, user_id: int) -> DocumentShare | None:
        if not are_possible_identifiers(document_id, user_id):
            return None
        record = self._session.get(
            DocumentShareRecord, (document_id, user_id), populate_existing=True
        )
        return _to_domain(record) if record else None

    def remove_share(self, document_id: int, user_id: int) -> bool:
        if not are_possible_identifiers(document_id, user_id):
            return False
        statement = (
            delete(DocumentShareRecord)
            .where(
                DocumentShareRecord.document_id == document_id,
                DocumentShareRecord.user_id == user_id,
            )
            .returning(DocumentShareRecord.user_id)
        )
        return self._session.execute(statement).first() is not None

    def list_shares_of_document(self, document_id: int) -> list[DocumentShare]:
        if not are_possible_identifiers(document_id):
            return []
        statement = (
            select(DocumentShareRecord)
            .where(DocumentShareRecord.document_id == document_id)
            .order_by(DocumentShareRecord.shared_at, DocumentShareRecord.user_id)
        )
        return [_to_domain(record) for record in self._session.scalars(statement)]


def _to_domain(record: DocumentShareRecord) -> DocumentShare:
    return DocumentShare(
        document_id=record.document_id, user_id=record.user_id, shared_at=record.shared_at
    )
