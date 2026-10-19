from sqlalchemy.orm import Session

from app.repositories.document_content_repository import DocumentContentRepository
from app.repositories.sqlalchemy_persistence.database_errors import (
    translating_constraint_violations,
)
from app.repositories.sqlalchemy_persistence.identifier_limits import (
    are_possible_identifiers,
)
from app.repositories.sqlalchemy_persistence.orm_models import DocumentContentRecord


class SqlAlchemyDocumentContentRepository(DocumentContentRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_content(self, document_id: int, content: str) -> None:
        with translating_constraint_violations():
            self._session.add(DocumentContentRecord(document_id=document_id, content=content))
            self._session.flush()

    def find_content(self, document_id: int) -> str | None:
        if not are_possible_identifiers(document_id):
            return None
        record = self._session.get(DocumentContentRecord, document_id, populate_existing=True)
        return record.content if record else None
