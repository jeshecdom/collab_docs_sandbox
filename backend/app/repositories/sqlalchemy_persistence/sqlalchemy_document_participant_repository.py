from collections.abc import Collection
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.domain.document_participant import DocumentParticipant
from app.repositories.document_participant_repository import DocumentParticipantRepository
from app.repositories.sqlalchemy_persistence.database_errors import (
    translating_constraint_violations,
)
from app.repositories.sqlalchemy_persistence.identifier_limits import (
    are_possible_identifiers,
)
from app.repositories.sqlalchemy_persistence.orm_models import DocumentParticipantRecord


class SqlAlchemyDocumentParticipantRepository(DocumentParticipantRepository):
    def __init__(self, session: Session) -> None:
        self._session = session

    def add_participant(
        self,
        document_id: int,
        user_id: int,
        participant_number: int,
        first_participated_at: datetime,
    ) -> DocumentParticipant:
        record = DocumentParticipantRecord(
            document_id=document_id,
            user_id=user_id,
            participant_number=participant_number,
            first_participated_at=first_participated_at,
        )
        with translating_constraint_violations():
            self._session.add(record)
            self._session.flush()
        return _to_domain(record)

    def find_participant(self, document_id: int, user_id: int) -> DocumentParticipant | None:
        if not are_possible_identifiers(document_id, user_id):
            return None
        record = self._session.get(
            DocumentParticipantRecord, (document_id, user_id), populate_existing=True
        )
        return _to_domain(record) if record else None

    def find_participants_by_user_ids(
        self, document_id: int, user_ids: Collection[int]
    ) -> dict[int, DocumentParticipant]:
        possible_user_ids = [user_id for user_id in user_ids if are_possible_identifiers(user_id)]
        if not are_possible_identifiers(document_id) or not possible_user_ids:
            return {}
        # Selects the participants of this document whose user is one of the given users.
        statement = select(DocumentParticipantRecord).where(
            DocumentParticipantRecord.document_id == document_id,
            DocumentParticipantRecord.user_id.in_(possible_user_ids),
        )
        return {record.user_id: _to_domain(record) for record in self._session.scalars(statement)}

    def find_highest_participant_number(self, document_id: int) -> int | None:
        if not are_possible_identifiers(document_id):
            return None
        statement = select(func.max(DocumentParticipantRecord.participant_number)).where(
            DocumentParticipantRecord.document_id == document_id
        )
        return self._session.scalar(statement)


def _to_domain(record: DocumentParticipantRecord) -> DocumentParticipant:
    return DocumentParticipant(
        document_id=record.document_id,
        user_id=record.user_id,
        participant_number=record.participant_number,
        first_participated_at=record.first_participated_at,
    )
