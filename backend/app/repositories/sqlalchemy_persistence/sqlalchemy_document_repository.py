from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.domain.document import Document
from app.repositories.document_repository import DocumentRepository
from app.repositories.sqlalchemy_persistence.database_errors import (
    translating_constraint_violations,
)
from app.repositories.sqlalchemy_persistence.identifier_limits import (
    are_possible_identifiers,
)
from app.repositories.sqlalchemy_persistence.orm_models import DocumentRecord, DocumentShareRecord


class SqlAlchemyDocumentRepository(DocumentRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_document(self, owner_id: int, title: str, created_at: datetime) -> Document:
        record = DocumentRecord(owner_id=owner_id, title=title, created_at=created_at)
        with translating_constraint_violations():
            self._session.add(record)
            self._session.flush()
        return _to_domain(record)

    def find_document_by_id(self, document_id: int) -> Document | None:
        if not are_possible_identifiers(document_id):
            return None
        # populate_existing makes the lookup hit the database even if the object was loaded
        # earlier, because bulk deletes (below) bypass the session's identity map.
        record = self._session.get(DocumentRecord, document_id, populate_existing=True)
        return _to_domain(record) if record else None

    def find_document_by_id_and_lock_row(self, document_id: int) -> Document | None:
        if not are_possible_identifiers(document_id):
            return None
        statement = (
            select(DocumentRecord)
            .where(DocumentRecord.document_id == document_id)
            .with_for_update()
        )
        record = self._session.scalar(statement)
        return _to_domain(record) if record else None

    def delete_document(self, document_id: int) -> bool:
        if not are_possible_identifiers(document_id):
            return False
        # A bulk DELETE lets the database cascade to contents, shares, participants and
        # comments; loading the ORM object first would make SQLAlchemy delete them itself.
        statement = (
            delete(DocumentRecord)
            .where(DocumentRecord.document_id == document_id)
            .returning(DocumentRecord.document_id)
        )
        return self._session.execute(statement).first() is not None

    def list_documents_owned_by(self, user_id: int) -> list[Document]:
        if not are_possible_identifiers(user_id):
            return []
        # Selects the documents whose owner is this user, newest first; the id breaks ties
        # between documents created at the same moment.
        statement = (
            select(DocumentRecord)
            .where(DocumentRecord.owner_id == user_id)
            .order_by(DocumentRecord.created_at.desc(), DocumentRecord.document_id.desc())
        )
        return [_to_domain(record) for record in self._session.scalars(statement)]

    def list_documents_shared_with(self, user_id: int) -> list[Document]:
        if not are_possible_identifiers(user_id):
            return []
        # Selects the documents that have a share row for this user (inner join on
        # document_shares), newest first; the id breaks ties between documents created at the
        # same moment. The owner's own documents have no such row, so they never appear.
        statement = (
            select(DocumentRecord)
            .join(
                DocumentShareRecord, DocumentShareRecord.document_id == DocumentRecord.document_id
            )
            .where(DocumentShareRecord.user_id == user_id)
            .order_by(DocumentRecord.created_at.desc(), DocumentRecord.document_id.desc())
        )
        return [_to_domain(record) for record in self._session.scalars(statement)]


def _to_domain(record: DocumentRecord) -> Document:
    return Document(
        document_id=record.document_id,
        owner_id=record.owner_id,
        title=record.title,
        created_at=record.created_at,
    )
