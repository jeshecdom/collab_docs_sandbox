"""Fake repositories and unit of work holding everything in memory.

Only the tables used by the services tested so far exist. A later milestone adds the others
here, and a service that touches a missing repository fails with an AttributeError.

Events published by a unit of work reach `InMemoryDatabase.event_broadcaster` when it commits.
"""

import copy
from collections.abc import Collection
from dataclasses import dataclass, field, replace
from datetime import datetime
from types import TracebackType
from typing import Self

from app.domain.comment import Comment
from app.domain.constraint_names import (
    DOCUMENT_PARTICIPANTS_NUMBER_UNIQUE,
    DOCUMENT_PARTICIPANTS_PRIMARY_KEY,
    DOCUMENT_SHARES_DOCUMENT_FOREIGN_KEY,
    DOCUMENT_SHARES_PRIMARY_KEY,
    REFRESH_TOKENS_HASH_UNIQUE,
    USERNAME_UNIQUE_IGNORING_CASE_INDEX,
)
from app.domain.document import Document
from app.domain.document_participant import DocumentParticipant
from app.domain.document_share import DocumentShare
from app.domain.exceptions import DatabaseConstraintViolationError
from app.domain.refresh_token import RefreshToken
from app.domain.user import User
from app.repositories.comment_repository import CommentRepository
from app.repositories.document_content_repository import DocumentContentRepository
from app.repositories.document_participant_repository import DocumentParticipantRepository
from app.repositories.document_repository import DocumentRepository
from app.repositories.document_share_repository import DocumentShareRepository
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.unit_of_work import UnitOfWork, UnitOfWorkFactory
from app.repositories.user_repository import UserRepository
from app.server_events.in_memory_event_broadcaster import InMemoryEventBroadcaster
from tests.fakes.fake_event_publisher import FakeEventPublisher


@dataclass
class InMemoryTables:
    users: dict[int, User] = field(default_factory=dict)
    refresh_tokens: dict[int, RefreshToken] = field(default_factory=dict)
    documents: dict[int, Document] = field(default_factory=dict)
    document_contents: dict[int, str] = field(default_factory=dict)
    # Keyed by (document_id, user_id), like the table's primary key.
    document_shares: dict[tuple[int, int], DocumentShare] = field(default_factory=dict)
    # Keyed by (document_id, user_id), like the table's primary key.
    document_participants: dict[tuple[int, int], DocumentParticipant] = field(default_factory=dict)
    comments: dict[int, Comment] = field(default_factory=dict)
    last_user_id: int = 0
    last_refresh_token_id: int = 0
    last_document_id: int = 0
    last_comment_id: int = 0


class FakeUserRepository(UserRepository):
    def __init__(self, tables: InMemoryTables) -> None:
        self._tables = tables

    def add_user(self, username: str, password_hash: str, created_at: datetime) -> User:
        # Looks at the table directly, as the database's unique index does, so a test can make
        # find_user_by_username blind to simulate a concurrent signup.
        if any(user.username.lower() == username.lower() for user in self._tables.users.values()):
            raise DatabaseConstraintViolationError(
                "duplicate username", USERNAME_UNIQUE_IGNORING_CASE_INDEX
            )
        self._tables.last_user_id += 1
        user = User(self._tables.last_user_id, username, password_hash, created_at)
        self._tables.users[user.user_id] = user
        return user

    def find_user_by_id(self, user_id: int) -> User | None:
        return self._tables.users.get(user_id)

    def find_users_by_ids(self, user_ids: Collection[int]) -> dict[int, User]:
        return {
            user_id: self._tables.users[user_id]
            for user_id in user_ids
            if user_id in self._tables.users
        }

    def find_user_by_username(self, username: str) -> User | None:
        for user in self._tables.users.values():
            if user.username.lower() == username.lower():
                return user
        return None


class FakeRefreshTokenRepository(RefreshTokenRepository):
    def __init__(self, tables: InMemoryTables) -> None:
        self._tables = tables

    def add_refresh_token(
        self, user_id: int, token_hash: str, created_at: datetime, expires_at: datetime
    ) -> RefreshToken:
        if any(token.token_hash == token_hash for token in self._tables.refresh_tokens.values()):
            raise DatabaseConstraintViolationError("duplicate token", REFRESH_TOKENS_HASH_UNIQUE)
        self._tables.last_refresh_token_id += 1
        refresh_token = RefreshToken(
            refresh_token_id=self._tables.last_refresh_token_id,
            user_id=user_id,
            token_hash=token_hash,
            created_at=created_at,
            expires_at=expires_at,
            revoked_at=None,
        )
        self._tables.refresh_tokens[refresh_token.refresh_token_id] = refresh_token
        return refresh_token

    def find_refresh_token_by_hash(self, token_hash: str) -> RefreshToken | None:
        for refresh_token in self._tables.refresh_tokens.values():
            if refresh_token.token_hash == token_hash:
                return refresh_token
        return None

    def revoke_refresh_token(self, refresh_token_id: int, revoked_at: datetime) -> bool:
        refresh_token = self._tables.refresh_tokens.get(refresh_token_id)
        if refresh_token is None or refresh_token.revoked_at is not None:
            return False
        self._tables.refresh_tokens[refresh_token_id] = replace(
            refresh_token, revoked_at=revoked_at
        )
        return True

    def delete_expired_refresh_tokens_of_user(self, user_id: int, now: datetime) -> int:
        expired_ids = [
            refresh_token.refresh_token_id
            for refresh_token in self._tables.refresh_tokens.values()
            if refresh_token.user_id == user_id and refresh_token.expires_at < now
        ]
        for refresh_token_id in expired_ids:
            del self._tables.refresh_tokens[refresh_token_id]
        return len(expired_ids)


class FakeDocumentRepository(DocumentRepository):
    def __init__(self, tables: InMemoryTables) -> None:
        self._tables = tables

    def add_document(self, owner_id: int, title: str, created_at: datetime) -> Document:
        self._tables.last_document_id += 1
        document = Document(self._tables.last_document_id, owner_id, title, created_at)
        self._tables.documents[document.document_id] = document
        return document

    def find_document_by_id(self, document_id: int) -> Document | None:
        return self._tables.documents.get(document_id)

    def find_document_by_id_and_lock_row(self, document_id: int) -> Document | None:
        # Units of work here never run concurrently, so there is nothing to lock.
        return self._tables.documents.get(document_id)

    def delete_document(self, document_id: int) -> bool:
        if document_id not in self._tables.documents:
            return False
        # The database removes dependent rows together with the document (ON DELETE CASCADE).
        del self._tables.documents[document_id]
        self._tables.document_contents.pop(document_id, None)
        self._tables.document_shares = {
            key: share
            for key, share in self._tables.document_shares.items()
            if share.document_id != document_id
        }
        self._tables.document_participants = {
            key: participant
            for key, participant in self._tables.document_participants.items()
            if participant.document_id != document_id
        }
        self._tables.comments = {
            comment_id: comment
            for comment_id, comment in self._tables.comments.items()
            if comment.document_id != document_id
        }
        return True

    def list_documents_owned_by(self, user_id: int) -> list[Document]:
        owned = [d for d in self._tables.documents.values() if d.owner_id == user_id]
        return _sorted_newest_first(owned)

    def list_documents_shared_with(self, user_id: int) -> list[Document]:
        shared = [
            self._tables.documents[share.document_id]
            for share in self._tables.document_shares.values()
            if share.user_id == user_id
        ]
        return _sorted_newest_first(shared)


def _sorted_newest_first(documents: list[Document]) -> list[Document]:
    return sorted(documents, key=lambda d: (d.created_at, d.document_id), reverse=True)


class FakeDocumentContentRepository(DocumentContentRepository):
    def __init__(self, tables: InMemoryTables) -> None:
        self._tables = tables

    def add_content(self, document_id: int, content: str) -> None:
        self._tables.document_contents[document_id] = content

    def find_content(self, document_id: int) -> str | None:
        return self._tables.document_contents.get(document_id)


class FakeDocumentShareRepository(DocumentShareRepository):
    def __init__(self, tables: InMemoryTables) -> None:
        self._tables = tables

    def add_share(self, document_id: int, user_id: int, shared_at: datetime) -> DocumentShare:
        # Looks at the table directly, as the database's constraints do, so a test can make
        # find_share blind to simulate a concurrent request.
        if document_id not in self._tables.documents:
            raise DatabaseConstraintViolationError(
                "unknown document", DOCUMENT_SHARES_DOCUMENT_FOREIGN_KEY
            )
        if (document_id, user_id) in self._tables.document_shares:
            raise DatabaseConstraintViolationError("duplicate share", DOCUMENT_SHARES_PRIMARY_KEY)
        share = DocumentShare(document_id, user_id, shared_at)
        self._tables.document_shares[(document_id, user_id)] = share
        return share

    def find_share(self, document_id: int, user_id: int) -> DocumentShare | None:
        return self._tables.document_shares.get((document_id, user_id))

    def remove_share(self, document_id: int, user_id: int) -> bool:
        return self._tables.document_shares.pop((document_id, user_id), None) is not None

    def list_shares_of_document(self, document_id: int) -> list[DocumentShare]:
        shares = [s for s in self._tables.document_shares.values() if s.document_id == document_id]
        return sorted(shares, key=lambda share: (share.shared_at, share.user_id))


class FakeDocumentParticipantRepository(DocumentParticipantRepository):
    def __init__(self, tables: InMemoryTables) -> None:
        self._tables = tables

    def add_participant(
        self,
        document_id: int,
        user_id: int,
        participant_number: int,
        first_participated_at: datetime,
    ) -> DocumentParticipant:
        # Looks at the table directly, as the database's constraints do, so a test can make
        # the find methods blind to simulate a concurrent request.
        if (document_id, user_id) in self._tables.document_participants:
            raise DatabaseConstraintViolationError(
                "duplicate participant", DOCUMENT_PARTICIPANTS_PRIMARY_KEY
            )
        if any(
            participant.document_id == document_id
            and participant.participant_number == participant_number
            for participant in self._tables.document_participants.values()
        ):
            raise DatabaseConstraintViolationError(
                "duplicate participant number", DOCUMENT_PARTICIPANTS_NUMBER_UNIQUE
            )
        participant = DocumentParticipant(
            document_id, user_id, participant_number, first_participated_at
        )
        self._tables.document_participants[(document_id, user_id)] = participant
        return participant

    def find_participant(self, document_id: int, user_id: int) -> DocumentParticipant | None:
        return self._tables.document_participants.get((document_id, user_id))

    def find_participants_by_user_ids(
        self, document_id: int, user_ids: Collection[int]
    ) -> dict[int, DocumentParticipant]:
        return {
            user_id: self._tables.document_participants[(document_id, user_id)]
            for user_id in user_ids
            if (document_id, user_id) in self._tables.document_participants
        }

    def find_highest_participant_number(self, document_id: int) -> int | None:
        numbers = [
            participant.participant_number
            for participant in self._tables.document_participants.values()
            if participant.document_id == document_id
        ]
        return max(numbers, default=None)


class FakeCommentRepository(CommentRepository):
    def __init__(self, tables: InMemoryTables) -> None:
        self._tables = tables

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
        self._tables.last_comment_id += 1
        comment = Comment(
            comment_id=self._tables.last_comment_id,
            document_id=document_id,
            author_id=author_id,
            start_offset=start_offset,
            end_offset=end_offset,
            selected_text=selected_text,
            body=body,
            created_at=created_at,
            last_edited_at=None,
            last_edited_by=None,
        )
        self._tables.comments[comment.comment_id] = comment
        return comment

    def find_comment_by_id(self, comment_id: int) -> Comment | None:
        return self._tables.comments.get(comment_id)

    def list_comments_of_document(self, document_id: int) -> list[Comment]:
        comments = [c for c in self._tables.comments.values() if c.document_id == document_id]
        return sorted(comments, key=lambda comment: (comment.created_at, comment.comment_id))

    def count_comments_by_document(self, document_ids: Collection[int]) -> dict[int, int]:
        counts: dict[int, int] = {}
        for comment in self._tables.comments.values():
            if comment.document_id in document_ids:
                counts[comment.document_id] = counts.get(comment.document_id, 0) + 1
        return counts

    def update_comment_body(
        self, comment_id: int, body: str, edited_at: datetime, edited_by_id: int
    ) -> Comment | None:
        comment = self._tables.comments.get(comment_id)
        if comment is None:
            return None
        updated = replace(comment, body=body, last_edited_at=edited_at, last_edited_by=edited_by_id)
        self._tables.comments[comment_id] = updated
        return updated

    def delete_comment(self, comment_id: int) -> bool:
        return self._tables.comments.pop(comment_id, None) is not None


class FakeUnitOfWork(UnitOfWork):
    """Works on a copy of the tables that replaces the originals only on commit, like a real
    transaction, so tests can tell whether a service rolled back."""

    def __init__(self, committed_tables: "InMemoryDatabase") -> None:
        self._database = committed_tables
        self._working_tables = InMemoryTables()
        self._fake_event_publisher = FakeEventPublisher()

    def __enter__(self) -> Self:
        self._working_tables = copy.deepcopy(self._database.tables)
        self.users = FakeUserRepository(self._working_tables)
        self.refresh_tokens = FakeRefreshTokenRepository(self._working_tables)
        self.documents = FakeDocumentRepository(self._working_tables)
        self.document_contents = FakeDocumentContentRepository(self._working_tables)
        self.document_shares = FakeDocumentShareRepository(self._working_tables)
        self.document_participants = FakeDocumentParticipantRepository(self._working_tables)
        self.comments = FakeCommentRepository(self._working_tables)
        self._fake_event_publisher = FakeEventPublisher()
        self.event_publisher = self._fake_event_publisher
        return self

    def __exit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        return None

    def commit(self) -> None:
        self._database.tables = self._working_tables
        # Only now, like the database: a unit of work that is abandoned delivers nothing.
        for document_id, event in self._fake_event_publisher.pending_events:
            self._database.event_broadcaster.deliver_event(document_id, event)
        self._fake_event_publisher.pending_events = []


class InMemoryDatabase(UnitOfWorkFactory):
    """The committed state, and the factory of units of work over it."""

    def __init__(self) -> None:
        self.tables = InMemoryTables()
        self.event_broadcaster = InMemoryEventBroadcaster()

    def create_unit_of_work(self) -> UnitOfWork:
        return FakeUnitOfWork(self)
