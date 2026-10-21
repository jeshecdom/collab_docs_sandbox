from abc import ABC, abstractmethod
from types import TracebackType
from typing import Self

from app.repositories.comment_repository import CommentRepository
from app.repositories.document_content_repository import DocumentContentRepository
from app.repositories.document_participant_repository import DocumentParticipantRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.document_share_repository import DocumentShareRepository
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.user_repository import UserRepository
from app.server_events.event_publisher import EventPublisher


class UnitOfWork(ABC):
    """One database transaction with all repositories participating in it.

    Use as a context manager. Leaving the block without calling commit() rolls
    everything back, so a service that raises never leaves partial changes.
    """

    users: UserRepository
    documents: DocumentRepository
    document_contents: DocumentContentRepository
    document_shares: DocumentShareRepository
    document_participants: DocumentParticipantRepository
    comments: CommentRepository
    refresh_tokens: RefreshTokenRepository
    # Not a table, but it takes part in the transaction like the repositories do: an event
    # published here is delivered only if the unit of work commits.
    event_publisher: EventPublisher

    @abstractmethod
    def __enter__(self) -> Self: ...

    @abstractmethod
    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...

    @abstractmethod
    def commit(self) -> None: ...


class UnitOfWorkFactory(ABC):
    """Services receive this and open a fresh unit of work per operation."""

    @abstractmethod
    def create_unit_of_work(self) -> UnitOfWork: ...
