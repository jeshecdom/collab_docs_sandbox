"""Cross-process delivery. Two `PostgresEventBroadcaster` instances in one test stand in for two
events-service worker processes: each has its own listener task and connection, and the only
thing they share is the database."""

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

import psycopg
import pytest

from app.domain.authenticated_user import AuthenticatedUser
from app.domain.exceptions import InvalidCommentBodyError
from app.repositories.sqlalchemy_persistence.database_engine import to_libpq_connection_string
from app.repositories.unit_of_work import UnitOfWorkFactory
from app.server_events.event_subscription import EventSubscription, EventSubscriptionClosedError
from app.server_events.events import (
    AccessRevoked,
    CommentCreated,
    CommentDeleted,
    CommentUpdated,
    DocumentDeleted,
    DocumentEvent,
)
from app.server_events.postgres.notification_event_loader import NotificationEventLoader
from app.server_events.postgres.postgres_event_broadcaster import PostgresEventBroadcaster
from app.services.clock import Clock
from app.services.comment_service import CommentService
from app.services.comment_validator import CommentValidator
from app.services.comment_view_builder import CommentViewBuilder
from app.services.document_access_policy import DocumentAccessPolicy
from app.services.document_service import DocumentService
from app.services.document_sharing_service import DocumentSharingService
from app.services.document_upload_validator import DocumentUploadValidator
from app.services.infrastructure.system_clock import SystemClock
from tests.database_helpers import to_libpq_conninfo
from tests.integration.builders import FIXED_TIME, add_document, add_user

pytestmark = pytest.mark.anyio

EVENT_TIMEOUT_IN_SECONDS = 10
NOTHING_EXPECTED_WAIT_IN_SECONDS = 0.5
MAX_DOCUMENT_LINES = 1000
MAX_LINE_LENGTH = 500


@dataclass(frozen=True)
class Scenario:
    """Alice owns a document with the text "Hello, world!", shared with bob."""

    alice: AuthenticatedUser
    bob: AuthenticatedUser
    document_id: int
    comment_service: CommentService
    document_service: DocumentService
    sharing_service: DocumentSharingService


@pytest.fixture
def scenario(unit_of_work_factory: UnitOfWorkFactory) -> Scenario:
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        alice = add_user(unit_of_work, "alice")
        bob = add_user(unit_of_work, "bob")
        document = add_document(unit_of_work, alice, content="Hello, world!")
        unit_of_work.document_shares.add_share(document.document_id, bob.user_id, FIXED_TIME)
        unit_of_work.commit()
    access_policy = DocumentAccessPolicy()
    clock: Clock = SystemClock()
    return Scenario(
        alice=AuthenticatedUser(alice.user_id, alice.username),
        bob=AuthenticatedUser(bob.user_id, bob.username),
        document_id=document.document_id,
        comment_service=CommentService(
            unit_of_work_factory, access_policy, CommentValidator(), CommentViewBuilder(), clock
        ),
        document_service=DocumentService(
            unit_of_work_factory,
            DocumentUploadValidator(MAX_DOCUMENT_LINES, MAX_LINE_LENGTH),
            access_policy,
            clock,
        ),
        sharing_service=DocumentSharingService(unit_of_work_factory, access_policy, clock),
    )


@pytest.fixture
async def create_broadcaster(
    clean_database_url: str, unit_of_work_factory: UnitOfWorkFactory
) -> AsyncIterator[Callable[[], PostgresEventBroadcaster]]:
    """Builds broadcasters the way the composition root does, and stops them afterwards."""
    broadcasters: list[PostgresEventBroadcaster] = []

    def create() -> PostgresEventBroadcaster:
        broadcaster = PostgresEventBroadcaster(
            connection_string=to_libpq_connection_string(clean_database_url),
            event_loader=NotificationEventLoader(unit_of_work_factory, CommentViewBuilder()),
        )
        broadcaster.start()
        broadcasters.append(broadcaster)
        return broadcaster

    yield create
    for broadcaster in broadcasters:
        await broadcaster.stop()


async def wait_for_event(subscription: EventSubscription) -> DocumentEvent:
    event = await subscription.wait_for_next_event(EVENT_TIMEOUT_IN_SECONDS)
    assert event is not None, "No event arrived."
    return event


def count_open_listener_connections(database_url: str) -> int:
    with psycopg.connect(to_libpq_conninfo(database_url), autocommit=True) as connection:
        row = connection.execute(
            "SELECT count(*) FROM pg_stat_activity "
            "WHERE datname = current_database() AND query LIKE 'LISTEN%'"
        ).fetchone()
    assert row is not None
    return int(row[0])


def terminate_listener_connections(database_url: str) -> None:
    with psycopg.connect(to_libpq_conninfo(database_url), autocommit=True) as connection:
        connection.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND query LIKE 'LISTEN%'"
        )


# --- delivery across instances ---


async def test_an_event_published_through_one_instance_reaches_subscribers_of_the_other(
    scenario: Scenario, create_broadcaster: Callable[[], PostgresEventBroadcaster]
) -> None:
    first_process = create_broadcaster()
    second_process = create_broadcaster()
    on_first_process = await first_process.subscribe(scenario.document_id, scenario.alice.user_id)
    on_second_process = await second_process.subscribe(scenario.document_id, scenario.bob.user_id)

    # The services publish through the database, not through either instance.
    comment = scenario.comment_service.create_comment(
        scenario.bob, scenario.document_id, 7, 12, "world", "Which world?"
    )

    assert await wait_for_event(on_first_process) == CommentCreated(comment)
    assert await wait_for_event(on_second_process) == CommentCreated(comment)


async def test_every_comment_change_reaches_subscribers_with_the_full_comment(
    scenario: Scenario, create_broadcaster: Callable[[], PostgresEventBroadcaster]
) -> None:
    subscription = await create_broadcaster().subscribe(
        scenario.document_id, scenario.alice.user_id
    )

    # Each step waits for its event: the listener loads the comment when it handles the
    # notification, so a change made before that would already show in the earlier event.
    created = scenario.comment_service.create_comment(
        scenario.bob, scenario.document_id, 0, 5, "Hello", "Original"
    )
    assert await wait_for_event(subscription) == CommentCreated(created)
    edited = scenario.comment_service.edit_comment(
        scenario.alice, scenario.document_id, created.comment_id, "Moderated"
    )
    assert await wait_for_event(subscription) == CommentUpdated(edited)
    scenario.comment_service.delete_comment(scenario.bob, scenario.document_id, created.comment_id)
    assert await wait_for_event(subscription) == CommentDeleted(created.comment_id)
    assert edited.last_edited_by is not None
    assert edited.last_edited_by.username == "alice"


async def test_only_subscribers_of_the_document_receive_its_events(
    scenario: Scenario,
    unit_of_work_factory: UnitOfWorkFactory,
    create_broadcaster: Callable[[], PostgresEventBroadcaster],
) -> None:
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        other_document = add_document(
            unit_of_work, add_user(unit_of_work, "carol"), content="Other text"
        )
        unit_of_work.commit()
    broadcaster = create_broadcaster()
    on_other_document = await broadcaster.subscribe(
        other_document.document_id, scenario.alice.user_id
    )
    on_this_document = await broadcaster.subscribe(scenario.document_id, scenario.alice.user_id)

    scenario.comment_service.create_comment(scenario.bob, scenario.document_id, 0, 5, "Hello", "Hi")

    assert isinstance(await wait_for_event(on_this_document), CommentCreated)
    assert await on_other_document.wait_for_next_event(NOTHING_EXPECTED_WAIT_IN_SECONDS) is None


async def test_deleting_a_document_reaches_every_subscriber_of_it(
    scenario: Scenario, create_broadcaster: Callable[[], PostgresEventBroadcaster]
) -> None:
    first_process = create_broadcaster()
    second_process = create_broadcaster()
    owner_stream = await first_process.subscribe(scenario.document_id, scenario.alice.user_id)
    collaborator_stream = await second_process.subscribe(scenario.document_id, scenario.bob.user_id)

    scenario.document_service.delete_document(scenario.alice, scenario.document_id)

    assert await wait_for_event(owner_stream) == DocumentDeleted()
    assert await wait_for_event(collaborator_stream) == DocumentDeleted()


async def test_revoking_access_reaches_only_the_streams_of_the_revoked_user_in_any_process(
    scenario: Scenario, create_broadcaster: Callable[[], PostgresEventBroadcaster]
) -> None:
    first_process = create_broadcaster()
    second_process = create_broadcaster()
    owner_stream = await first_process.subscribe(scenario.document_id, scenario.alice.user_id)
    revoked_on_first_process = await first_process.subscribe(
        scenario.document_id, scenario.bob.user_id
    )
    revoked_on_second_process = await second_process.subscribe(
        scenario.document_id, scenario.bob.user_id
    )

    scenario.sharing_service.revoke_access_of_user(
        scenario.alice, scenario.document_id, scenario.bob.user_id
    )

    assert await wait_for_event(revoked_on_first_process) == AccessRevoked(scenario.bob.user_id)
    assert await wait_for_event(revoked_on_second_process) == AccessRevoked(scenario.bob.user_id)
    assert await owner_stream.wait_for_next_event(NOTHING_EXPECTED_WAIT_IN_SECONDS) is None


# --- transactions ---


async def test_a_rolled_back_change_publishes_nothing(
    scenario: Scenario,
    unit_of_work_factory: UnitOfWorkFactory,
    create_broadcaster: Callable[[], PostgresEventBroadcaster],
) -> None:
    subscription = await create_broadcaster().subscribe(
        scenario.document_id, scenario.alice.user_id
    )

    with pytest.raises(RuntimeError), unit_of_work_factory.create_unit_of_work() as unit_of_work:
        unit_of_work.event_publisher.publish(scenario.document_id, CommentDeleted(comment_id=1))
        raise RuntimeError("The operation failed after publishing.")

    assert await subscription.wait_for_next_event(NOTHING_EXPECTED_WAIT_IN_SECONDS) is None


async def test_a_rejected_request_publishes_nothing(
    scenario: Scenario, create_broadcaster: Callable[[], PostgresEventBroadcaster]
) -> None:
    subscription = await create_broadcaster().subscribe(
        scenario.document_id, scenario.alice.user_id
    )

    with pytest.raises(InvalidCommentBodyError):
        scenario.comment_service.create_comment(
            scenario.bob, scenario.document_id, 0, 5, "Hello", "   "
        )

    assert await subscription.wait_for_next_event(NOTHING_EXPECTED_WAIT_IN_SECONDS) is None


# --- subscriptions ---


async def test_closing_a_subscription_releases_it(
    scenario: Scenario, create_broadcaster: Callable[[], PostgresEventBroadcaster]
) -> None:
    broadcaster = create_broadcaster()
    subscription = await broadcaster.subscribe(scenario.document_id, scenario.alice.user_id)
    await broadcaster.subscribe(scenario.document_id, scenario.bob.user_id)

    subscription.close()

    assert broadcaster.count_open_subscriptions() == 1


async def test_a_closed_subscription_receives_no_more_events(
    scenario: Scenario, create_broadcaster: Callable[[], PostgresEventBroadcaster]
) -> None:
    broadcaster = create_broadcaster()
    closed = await broadcaster.subscribe(scenario.document_id, scenario.alice.user_id)
    open_one = await broadcaster.subscribe(scenario.document_id, scenario.alice.user_id)
    closed.close()

    scenario.comment_service.create_comment(scenario.bob, scenario.document_id, 0, 5, "Hello", "Hi")

    assert isinstance(await wait_for_event(open_one), CommentCreated)
    with pytest.raises(EventSubscriptionClosedError):
        await closed.wait_for_next_event(0)


async def test_stopping_a_broadcaster_closes_its_subscriptions_and_its_connection(
    scenario: Scenario,
    clean_database_url: str,
    create_broadcaster: Callable[[], PostgresEventBroadcaster],
) -> None:
    broadcaster = create_broadcaster()
    subscription = await broadcaster.subscribe(scenario.document_id, scenario.alice.user_id)
    assert count_open_listener_connections(clean_database_url) == 1

    await broadcaster.stop()

    with pytest.raises(EventSubscriptionClosedError):
        await subscription.wait_for_next_event(0)
    assert count_open_listener_connections(clean_database_url) == 0


async def test_a_broadcaster_that_was_not_started_opens_no_connection(
    clean_database_url: str, unit_of_work_factory: UnitOfWorkFactory
) -> None:
    PostgresEventBroadcaster(
        connection_string=to_libpq_connection_string(clean_database_url),
        event_loader=NotificationEventLoader(unit_of_work_factory, CommentViewBuilder()),
    )

    assert count_open_listener_connections(clean_database_url) == 0


async def test_starting_the_broadcaster_opens_exactly_one_listener_connection(
    scenario: Scenario,
    clean_database_url: str,
    create_broadcaster: Callable[[], PostgresEventBroadcaster],
) -> None:
    broadcaster = create_broadcaster()

    # subscribe() returns only once LISTEN is active.
    await broadcaster.subscribe(scenario.document_id, scenario.alice.user_id)
    await broadcaster.subscribe(scenario.document_id, scenario.bob.user_id)

    assert count_open_listener_connections(clean_database_url) == 1


# --- losing the listener's connection ---


async def test_losing_the_connection_closes_open_subscriptions_so_that_clients_refetch(
    scenario: Scenario,
    clean_database_url: str,
    create_broadcaster: Callable[[], PostgresEventBroadcaster],
) -> None:
    broadcaster = create_broadcaster()
    subscription = await broadcaster.subscribe(scenario.document_id, scenario.alice.user_id)

    terminate_listener_connections(clean_database_url)

    # Events may have been sent while the listener was away, so the stream must not go on
    # silently: it ends and the client reconnects, refetching all comments.
    with pytest.raises(EventSubscriptionClosedError):
        await subscription.wait_for_next_event(EVENT_TIMEOUT_IN_SECONDS)


async def test_the_listener_reconnects_and_delivers_events_to_new_subscriptions(
    scenario: Scenario,
    clean_database_url: str,
    create_broadcaster: Callable[[], PostgresEventBroadcaster],
) -> None:
    broadcaster = create_broadcaster()
    old_subscription = await broadcaster.subscribe(scenario.document_id, scenario.alice.user_id)
    terminate_listener_connections(clean_database_url)
    with pytest.raises(EventSubscriptionClosedError):
        await old_subscription.wait_for_next_event(EVENT_TIMEOUT_IN_SECONDS)

    # subscribe() waits for the listener to be connected again before it registers, so the
    # new subscription cannot miss the event below.
    new_subscription = await broadcaster.subscribe(scenario.document_id, scenario.alice.user_id)
    comment = scenario.comment_service.create_comment(
        scenario.bob, scenario.document_id, 0, 5, "Hello", "Hi"
    )

    assert await wait_for_event(new_subscription) == CommentCreated(comment)
    assert count_open_listener_connections(clean_database_url) == 1
