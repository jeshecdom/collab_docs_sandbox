"""Concurrent comments against the real database, where the row lock that numbers participants
actually matters. Unit tests with fakes cannot show it, because their units of work never run
at the same time."""

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Self

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.domain.authenticated_user import AuthenticatedUser
from app.domain.comment_view import CommentView
from app.repositories.sqlalchemy_persistence.sqlalchemy_document_content_repository import (
    SqlAlchemyDocumentContentRepository,
)
from app.repositories.sqlalchemy_persistence.sqlalchemy_unit_of_work import SqlAlchemyUnitOfWork
from app.repositories.unit_of_work import UnitOfWork, UnitOfWorkFactory
from app.services.comment_service import CommentService
from app.services.comment_validator import CommentValidator
from app.services.comment_view_builder import CommentViewBuilder
from app.services.document_access_policy import DocumentAccessPolicy
from app.services.infrastructure.system_clock import SystemClock
from tests.integration.builders import FIXED_TIME, add_document, add_user

_TIMEOUT_IN_SECONDS = 30
_DOCUMENT_CONTENT = "Hello, world!"


class _RendezvousAfterReadingContentRepository(SqlAlchemyDocumentContentRepository):
    """Makes the concurrent requests of a test reach the same point together.

    `create_comment` reads the content before it locks the document row, so holding every
    request here until all have arrived makes them all try to take the lock at the same
    moment. Without the lock they would all go on to read the same highest participant number.
    """

    def __init__(self, session: Session, rendezvous: threading.Barrier) -> None:
        super().__init__(session)
        self._rendezvous = rendezvous

    def find_content(self, document_id: int) -> str | None:
        content = super().find_content(document_id)
        self._rendezvous.wait(timeout=_TIMEOUT_IN_SECONDS)
        return content


class _RendezvousUnitOfWork(SqlAlchemyUnitOfWork):
    def __init__(
        self, session_factory: sessionmaker[Session], rendezvous: threading.Barrier
    ) -> None:
        super().__init__(session_factory)
        self._rendezvous = rendezvous

    def __enter__(self) -> Self:
        super().__enter__()
        # The session is the parent's private detail, but a subclass is allowed to share it:
        # the replaced repository must work in the same transaction as the others.
        assert self._session is not None
        self.document_contents = _RendezvousAfterReadingContentRepository(
            self._session, self._rendezvous
        )
        return self


class _RendezvousUnitOfWorkFactory(UnitOfWorkFactory):
    def __init__(self, engine: Engine, rendezvous: threading.Barrier) -> None:
        self._session_factory = sessionmaker(bind=engine, expire_on_commit=False)
        self._rendezvous = rendezvous

    def create_unit_of_work(self) -> UnitOfWork:
        return _RendezvousUnitOfWork(self._session_factory, self._rendezvous)


def _post_two_comments_at_the_same_moment(
    database_engine: Engine,
    first_author: AuthenticatedUser,
    second_author: AuthenticatedUser,
    document_id: int,
) -> list[CommentView]:
    comment_service = CommentService(
        unit_of_work_factory=_RendezvousUnitOfWorkFactory(
            database_engine, threading.Barrier(2, timeout=_TIMEOUT_IN_SECONDS)
        ),
        access_policy=DocumentAccessPolicy(),
        validator=CommentValidator(),
        view_builder=CommentViewBuilder(),
        clock=SystemClock(),
    )

    def post_by(author: AuthenticatedUser) -> Callable[[], CommentView]:
        return lambda: comment_service.create_comment(
            author, document_id, 0, 5, "Hello", f"Comment of {author.username}"
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(post_by(first_author)), executor.submit(post_by(second_author))]
        # result() re-raises whatever a request failed with, so a lost race fails the test.
        return [future.result(timeout=_TIMEOUT_IN_SECONDS) for future in futures]


@pytest.fixture
def shared_document_id(
    unit_of_work_factory: UnitOfWorkFactory,
) -> tuple[int, AuthenticatedUser, AuthenticatedUser]:
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        alice = add_user(unit_of_work, "alice")
        bob = add_user(unit_of_work, "bob")
        document = add_document(unit_of_work, alice, content=_DOCUMENT_CONTENT)
        unit_of_work.document_shares.add_share(document.document_id, bob.user_id, FIXED_TIME)
        unit_of_work.commit()
    return (
        document.document_id,
        AuthenticatedUser(alice.user_id, alice.username),
        AuthenticatedUser(bob.user_id, bob.username),
    )


def test_two_first_comments_at_the_same_moment_get_different_participant_numbers(
    database_engine: Engine,
    shared_document_id: tuple[int, AuthenticatedUser, AuthenticatedUser],
) -> None:
    document_id, alice, bob = shared_document_id

    comments = _post_two_comments_at_the_same_moment(database_engine, alice, bob, document_id)

    numbers_by_username = {c.author.username: c.author.participant_number for c in comments}
    assert sorted(numbers_by_username.values()) == [1, 2]
    assert set(numbers_by_username) == {"alice", "bob"}


def test_two_first_comments_of_the_same_user_at_the_same_moment_share_one_number(
    database_engine: Engine,
    shared_document_id: tuple[int, AuthenticatedUser, AuthenticatedUser],
    unit_of_work_factory: UnitOfWorkFactory,
) -> None:
    document_id, alice, _ = shared_document_id

    comments = _post_two_comments_at_the_same_moment(database_engine, alice, alice, document_id)

    assert [comment.author.participant_number for comment in comments] == [1, 1]
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        stored_comments = unit_of_work.comments.list_comments_of_document(document_id)
    assert len(stored_comments) == 2
