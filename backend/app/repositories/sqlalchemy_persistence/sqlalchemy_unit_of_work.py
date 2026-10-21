from types import TracebackType
from typing import Self

from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.repositories.sqlalchemy_persistence.sqlalchemy_comment_repository import (
    SqlAlchemyCommentRepository,
)
from app.repositories.sqlalchemy_persistence.sqlalchemy_document_content_repository import (
    SqlAlchemyDocumentContentRepository,
)
from app.repositories.sqlalchemy_persistence.sqlalchemy_document_participant_repository import (
    SqlAlchemyDocumentParticipantRepository,
)
from app.repositories.sqlalchemy_persistence.sqlalchemy_document_repository import (
    SqlAlchemyDocumentRepository,
)
from app.repositories.sqlalchemy_persistence.sqlalchemy_document_share_repository import (
    SqlAlchemyDocumentShareRepository,
)
from app.repositories.sqlalchemy_persistence.sqlalchemy_event_publisher import (
    SqlAlchemyEventPublisher,
)
from app.repositories.sqlalchemy_persistence.sqlalchemy_refresh_token_repository import (
    SqlAlchemyRefreshTokenRepository,
)
from app.repositories.sqlalchemy_persistence.sqlalchemy_user_repository import (
    SqlAlchemyUserRepository,
)
from app.repositories.unit_of_work import UnitOfWork, UnitOfWorkFactory


class SqlAlchemyUnitOfWork(UnitOfWork):
    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory
        self._session: Session | None = None

    def __enter__(self) -> Self:
        session = self._session_factory()
        self._session = session
        self.users = SqlAlchemyUserRepository(session)
        self.documents = SqlAlchemyDocumentRepository(session)
        self.document_contents = SqlAlchemyDocumentContentRepository(session)
        self.document_shares = SqlAlchemyDocumentShareRepository(session)
        self.document_participants = SqlAlchemyDocumentParticipantRepository(session)
        self.comments = SqlAlchemyCommentRepository(session)
        self.refresh_tokens = SqlAlchemyRefreshTokenRepository(session)
        self.event_publisher = SqlAlchemyEventPublisher(session)
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        # Closing a session rolls back whatever was not committed.
        if self._session is not None:
            self._session.close()
            self._session = None

    def commit(self) -> None:
        if self._session is None:
            raise RuntimeError("commit() was called outside a `with` block.")
        self._session.commit()


class SqlAlchemyUnitOfWorkFactory(UnitOfWorkFactory):
    def __init__(self, engine: Engine) -> None:
        # Objects stay readable after commit; repositories return plain dataclasses anyway.
        self._session_factory = sessionmaker(bind=engine, expire_on_commit=False)

    def create_unit_of_work(self) -> UnitOfWork:
        return SqlAlchemyUnitOfWork(self._session_factory)
