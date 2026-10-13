from abc import ABC, abstractmethod
from datetime import datetime

from app.domain.document_share import DocumentShare


class DocumentShareRepository(ABC):
    """Simple operations on the document_shares table, with no business rules.

    Services decide whether a change is allowed before calling. The database constraints are
    only a safety net: a violated one raises DatabaseConstraintViolationError, after which
    the transaction must be rolled back and not reused.
    """

    @abstractmethod
    def add_share(self, document_id: int, user_id: int, shared_at: datetime) -> DocumentShare: ...

    @abstractmethod
    def find_share(self, document_id: int, user_id: int) -> DocumentShare | None: ...

    @abstractmethod
    def remove_share(self, document_id: int, user_id: int) -> bool:
        """Returns whether a share was removed."""

    @abstractmethod
    def list_shares_of_document(self, document_id: int) -> list[DocumentShare]:
        """Oldest share first."""
