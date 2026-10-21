from abc import ABC, abstractmethod
from collections.abc import Collection
from datetime import datetime

from app.domain.document_participant import DocumentParticipant


class DocumentParticipantRepository(ABC):
    """Simple operations on the document_participants table, with no business rules.

    Services decide whether a change is allowed before calling. The database constraints are
    only a safety net: a violated one raises DatabaseConstraintViolationError, after which
    the transaction must be rolled back and not reused.
    """

    @abstractmethod
    def add_participant(
        self,
        document_id: int,
        user_id: int,
        participant_number: int,
        first_participated_at: datetime,
    ) -> DocumentParticipant: ...

    @abstractmethod
    def find_participant(self, document_id: int, user_id: int) -> DocumentParticipant | None: ...

    @abstractmethod
    def find_participants_by_user_ids(
        self, document_id: int, user_ids: Collection[int]
    ) -> dict[int, DocumentParticipant]:
        """The participants of the document among the given users, keyed by user id.

        Users who never commented on the document are absent from the result.
        """

    @abstractmethod
    def find_highest_participant_number(self, document_id: int) -> int | None:
        """None when the document has no participants. The next number is the service's choice."""
