from abc import ABC, abstractmethod
from datetime import datetime

from app.domain.document import Document


class DocumentRepository(ABC):
    """Simple operations on the documents table, with no business rules.

    Services decide whether a change is allowed before calling. The database constraints are
    only a safety net: a violated one raises DatabaseConstraintViolationError, after which
    the transaction must be rolled back and not reused.
    """

    @abstractmethod
    def add_document(self, owner_id: int, title: str, created_at: datetime) -> Document: ...

    @abstractmethod
    def find_document_by_id(self, document_id: int) -> Document | None: ...

    @abstractmethod
    def find_document_by_id_and_lock_row(self, document_id: int) -> Document | None:
        """Like find_document_by_id, but holds a row lock until the transaction ends.

        Lets a service serialize concurrent changes that depend on one document.
        """

    @abstractmethod
    def delete_document(self, document_id: int) -> bool:
        """Returns whether a document was deleted. Dependent rows are removed by the database."""

    @abstractmethod
    def list_documents_owned_by(self, user_id: int) -> list[Document]:
        """Newest first."""

    @abstractmethod
    def list_documents_shared_with(self, user_id: int) -> list[Document]:
        """Documents with a share row for this user, newest first."""
