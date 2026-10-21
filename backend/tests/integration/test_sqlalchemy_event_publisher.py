"""The publisher against a real database, using a plain PostgreSQL connection as the listener so
that the test sees exactly what PostgreSQL delivers and when."""

from collections.abc import Iterator

import psycopg
import pytest

from app.repositories.unit_of_work import UnitOfWorkFactory
from app.server_events.events import AccessRevoked, CommentDeleted, DocumentDeleted
from app.server_events.notification_channel import DOCUMENT_EVENTS_CHANNEL
from tests.database_helpers import to_libpq_conninfo

NOTIFICATION_TIMEOUT_IN_SECONDS = 5
SHORT_WAIT_IN_SECONDS = 0.3


@pytest.fixture
def listening_connection(clean_database_url: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(to_libpq_conninfo(clean_database_url), autocommit=True) as connection:
        connection.execute(f'LISTEN "{DOCUMENT_EVENTS_CHANNEL}"')
        yield connection


def read_payloads(connection: psycopg.Connection, wait_in_seconds: float) -> list[str]:
    return [notification.payload for notification in connection.notifies(timeout=wait_in_seconds)]


def test_a_published_event_is_sent_to_listeners_when_the_unit_of_work_commits(
    unit_of_work_factory: UnitOfWorkFactory, listening_connection: psycopg.Connection
) -> None:
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        unit_of_work.event_publisher.publish(7, DocumentDeleted())
        unit_of_work.commit()

    payloads = read_payloads(listening_connection, NOTIFICATION_TIMEOUT_IN_SECONDS)

    assert payloads[:1] == ['{"type":"document.deleted","document_id":7}']


def test_nothing_is_sent_before_the_unit_of_work_commits(
    unit_of_work_factory: UnitOfWorkFactory, listening_connection: psycopg.Connection
) -> None:
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        unit_of_work.event_publisher.publish(7, DocumentDeleted())

        payloads_before_commit = read_payloads(listening_connection, SHORT_WAIT_IN_SECONDS)

        unit_of_work.commit()

    assert payloads_before_commit == []


def test_a_unit_of_work_that_is_not_committed_sends_nothing(
    unit_of_work_factory: UnitOfWorkFactory, listening_connection: psycopg.Connection
) -> None:
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        unit_of_work.event_publisher.publish(7, DocumentDeleted())

    assert read_payloads(listening_connection, SHORT_WAIT_IN_SECONDS) == []


def test_a_unit_of_work_that_fails_sends_nothing(
    unit_of_work_factory: UnitOfWorkFactory, listening_connection: psycopg.Connection
) -> None:
    with pytest.raises(RuntimeError), unit_of_work_factory.create_unit_of_work() as unit_of_work:
        unit_of_work.event_publisher.publish(7, DocumentDeleted())
        raise RuntimeError("The operation failed after publishing.")

    assert read_payloads(listening_connection, SHORT_WAIT_IN_SECONDS) == []


def test_events_of_one_unit_of_work_arrive_together_and_in_order(
    unit_of_work_factory: UnitOfWorkFactory, listening_connection: psycopg.Connection
) -> None:
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        unit_of_work.event_publisher.publish(7, CommentDeleted(comment_id=1))
        unit_of_work.event_publisher.publish(7, AccessRevoked(user_id=51))
        unit_of_work.commit()

    payloads = read_payloads(listening_connection, NOTIFICATION_TIMEOUT_IN_SECONDS)

    assert payloads == [
        '{"type":"comment.deleted","document_id":7,"comment_id":1}',
        '{"type":"access.revoked","document_id":7,"user_id":51}',
    ]
