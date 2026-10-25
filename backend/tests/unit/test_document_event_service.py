import asyncio
import threading
from datetime import UTC, datetime

import pytest

from app.domain.exceptions import DocumentNotFoundError
from app.repositories.unit_of_work import UnitOfWork, UnitOfWorkFactory
from app.server_events.events import AccessRevoked, CommentCreated, DocumentDeleted
from app.services.document_access_policy import DocumentAccessPolicy
from app.services.document_event_service import DocumentEventService
from tests.fakes.fake_clock import FakeClock
from tests.fakes.in_memory_persistence import InMemoryDatabase
from tests.unit.document_test_setup import DocumentTestSetup, build_document_test_setup

pytestmark = pytest.mark.anyio

NOON = datetime(2026, 10, 5, 12, 0, tzinfo=UTC)
NOT_AN_EXISTING_DOCUMENT_ID = 9999
NO_WAIT = 0
TIMEOUT_IN_SECONDS = 10


def build_setup() -> tuple[DocumentTestSetup, DocumentEventService]:
    setup = build_document_test_setup(FakeClock(NOON), max_document_lines=1000, max_line_length=500)
    event_service = DocumentEventService(
        unit_of_work_factory=setup.database,
        access_policy=DocumentAccessPolicy(),
        event_broadcaster=setup.database.event_broadcaster,
    )
    return setup, event_service


class GatedUnitOfWorkFactory(UnitOfWorkFactory):
    """Holds every unit of work back until the test opens the gate, so that a test can say
    exactly while which database access something else must still work."""

    def __init__(self, database: InMemoryDatabase) -> None:
        self._database = database
        self.waiting_at_gate = threading.Event()
        self.gate_is_open = threading.Event()

    def create_unit_of_work(self) -> UnitOfWork:
        self.waiting_at_gate.set()
        if not self.gate_is_open.wait(TIMEOUT_IN_SECONDS):
            raise TimeoutError("The test never opened the gate.")
        return self._database.create_unit_of_work()


async def test_the_owner_receives_the_events_of_the_document() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)
    setup.add_share(document_id, bob, NOON)
    subscription = await event_service.subscribe_to_events_of_document(alice, document_id)

    comment = setup.comment_service.create_comment(bob, document_id, 7, 12, "world", "Which?")

    assert await subscription.wait_for_next_event(NO_WAIT) == CommentCreated(comment)


async def test_a_collaborator_receives_the_events_of_the_document() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)
    setup.add_share(document_id, bob, NOON)
    subscription = await event_service.subscribe_to_events_of_document(bob, document_id)

    setup.document_service.delete_document(alice, document_id)

    assert await subscription.wait_for_next_event(NO_WAIT) == DocumentDeleted()


async def test_a_user_without_access_is_told_the_document_does_not_exist() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)

    with pytest.raises(DocumentNotFoundError):
        await event_service.subscribe_to_events_of_document(carol, document_id)


async def test_a_document_that_does_not_exist_is_reported_as_not_found() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")

    with pytest.raises(DocumentNotFoundError):
        await event_service.subscribe_to_events_of_document(alice, NOT_AN_EXISTING_DOCUMENT_ID)


async def test_a_refused_user_is_not_left_subscribed() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)

    with pytest.raises(DocumentNotFoundError):
        await event_service.subscribe_to_events_of_document(carol, document_id)

    assert setup.database.event_broadcaster.count_open_subscriptions() == 0


async def test_only_the_revoked_collaborator_hears_about_the_revocation() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    carol = setup.add_user("carol")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)
    setup.add_share(document_id, bob, NOON)
    setup.add_share(document_id, carol, NOON)
    owner_stream = await event_service.subscribe_to_events_of_document(alice, document_id)
    bob_stream = await event_service.subscribe_to_events_of_document(bob, document_id)
    carol_stream = await event_service.subscribe_to_events_of_document(carol, document_id)

    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    assert await bob_stream.wait_for_next_event(NO_WAIT) == AccessRevoked(bob.user_id)
    assert await owner_stream.wait_for_next_event(NO_WAIT) is None
    assert await carol_stream.wait_for_next_event(NO_WAIT) is None


async def test_a_revoked_collaborator_can_no_longer_open_a_stream() -> None:
    setup, event_service = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)
    setup.add_share(document_id, bob, NOON)
    setup.sharing_service.revoke_access_of_user(alice, document_id, bob.user_id)

    with pytest.raises(DocumentNotFoundError):
        await event_service.subscribe_to_events_of_document(bob, document_id)


# --- the event loop is never blocked by database access ---


async def test_a_slow_access_check_does_not_hold_up_the_events_of_other_streams() -> None:
    setup, _ = build_setup()
    alice = setup.add_user("alice")
    bob = setup.add_user("bob")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)
    setup.add_share(document_id, bob, NOON)
    broadcaster = setup.database.event_broadcaster
    gated_database = GatedUnitOfWorkFactory(setup.database)
    slow_event_service = DocumentEventService(gated_database, DocumentAccessPolicy(), broadcaster)
    other_stream = await broadcaster.subscribe(document_id, bob.user_id)
    opening_stream = asyncio.create_task(
        slow_event_service.subscribe_to_events_of_document(alice, document_id)
    )
    # Waits in a worker thread, so that this wait does not block the loop either.
    await asyncio.to_thread(gated_database.waiting_at_gate.wait, TIMEOUT_IN_SECONDS)

    # The access check is now stuck in the database. If it ran on the event loop, the loop
    # would be stuck with it and this stream could not be served.
    broadcaster.deliver_event(document_id, DocumentDeleted())
    event_of_other_stream = await other_stream.wait_for_next_event(TIMEOUT_IN_SECONDS)

    assert event_of_other_stream == DocumentDeleted()
    assert not opening_stream.done()
    gated_database.gate_is_open.set()
    assert await opening_stream is not None


async def test_a_stream_that_is_cancelled_while_its_access_is_checked_is_not_left_subscribed() -> (
    None
):
    """What happens when the client goes away before its stream has opened."""
    setup, _ = build_setup()
    alice = setup.add_user("alice")
    document_id = setup.add_document(alice, "notes.txt", "Hello, world!", NOON)
    broadcaster = setup.database.event_broadcaster
    gated_database = GatedUnitOfWorkFactory(setup.database)
    slow_event_service = DocumentEventService(gated_database, DocumentAccessPolicy(), broadcaster)
    opening_stream = asyncio.create_task(
        slow_event_service.subscribe_to_events_of_document(alice, document_id)
    )
    await asyncio.to_thread(gated_database.waiting_at_gate.wait, TIMEOUT_IN_SECONDS)
    assert broadcaster.count_open_subscriptions() == 1

    opening_stream.cancel()
    gated_database.gate_is_open.set()
    with pytest.raises(asyncio.CancelledError):
        await opening_stream

    assert broadcaster.count_open_subscriptions() == 0
