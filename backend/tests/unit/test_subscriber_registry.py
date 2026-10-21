import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.server_events.event_subscription import EventSubscriptionClosedError
from app.server_events.events import AccessRevoked, CommentDeleted, DocumentDeleted
from app.server_events.subscriber_registry import SubscriberRegistry

_TIMEOUT_IN_SECONDS = 10
_NO_WAIT = 0


def test_an_event_reaches_every_subscription_of_its_document() -> None:
    registry = SubscriberRegistry()
    first = registry.register_subscription(document_id=7, user_id=1)
    second = registry.register_subscription(document_id=7, user_id=2)

    registry.deliver_event(7, CommentDeleted(comment_id=103))

    assert first.wait_for_next_event(_NO_WAIT) == CommentDeleted(comment_id=103)
    assert second.wait_for_next_event(_NO_WAIT) == CommentDeleted(comment_id=103)


def test_an_event_does_not_reach_subscriptions_of_other_documents() -> None:
    registry = SubscriberRegistry()
    other_document = registry.register_subscription(document_id=8, user_id=1)

    registry.deliver_event(7, CommentDeleted(comment_id=103))

    assert other_document.wait_for_next_event(_NO_WAIT) is None


def test_events_arrive_in_the_order_they_were_delivered() -> None:
    registry = SubscriberRegistry()
    subscription = registry.register_subscription(document_id=7, user_id=1)

    registry.deliver_event(7, CommentDeleted(comment_id=1))
    registry.deliver_event(7, CommentDeleted(comment_id=2))
    registry.deliver_event(7, DocumentDeleted())

    assert subscription.wait_for_next_event(_NO_WAIT) == CommentDeleted(comment_id=1)
    assert subscription.wait_for_next_event(_NO_WAIT) == CommentDeleted(comment_id=2)
    assert subscription.wait_for_next_event(_NO_WAIT) == DocumentDeleted()


def test_access_revoked_reaches_only_the_subscriptions_of_the_revoked_user() -> None:
    registry = SubscriberRegistry()
    revoked_user_first_stream = registry.register_subscription(document_id=7, user_id=51)
    revoked_user_second_stream = registry.register_subscription(document_id=7, user_id=51)
    other_user = registry.register_subscription(document_id=7, user_id=42)

    registry.deliver_event(7, AccessRevoked(user_id=51))

    assert revoked_user_first_stream.wait_for_next_event(_NO_WAIT) == AccessRevoked(user_id=51)
    assert revoked_user_second_stream.wait_for_next_event(_NO_WAIT) == AccessRevoked(user_id=51)
    assert other_user.wait_for_next_event(_NO_WAIT) is None


def test_waiting_without_an_event_returns_none_after_the_timeout() -> None:
    registry = SubscriberRegistry()
    subscription = registry.register_subscription(document_id=7, user_id=1)

    assert subscription.wait_for_next_event(0.01) is None


def test_a_waiting_reader_receives_an_event_delivered_from_another_thread() -> None:
    registry = SubscriberRegistry()
    subscription = registry.register_subscription(document_id=7, user_id=1)
    threading.Timer(0.05, registry.deliver_event, (7, CommentDeleted(comment_id=5))).start()

    assert subscription.wait_for_next_event(_TIMEOUT_IN_SECONDS) == CommentDeleted(comment_id=5)


def test_closing_a_subscription_releases_it() -> None:
    registry = SubscriberRegistry()
    subscription = registry.register_subscription(document_id=7, user_id=1)
    registry.register_subscription(document_id=7, user_id=2)

    subscription.close()

    assert registry.count_open_subscriptions() == 1


def test_the_last_subscription_of_a_document_leaves_no_trace_of_the_document() -> None:
    registry = SubscriberRegistry()
    subscription = registry.register_subscription(document_id=7, user_id=1)

    subscription.close()

    assert not registry.has_subscriptions_of_document(7)


def test_closing_twice_is_harmless() -> None:
    registry = SubscriberRegistry()
    subscription = registry.register_subscription(document_id=7, user_id=1)

    subscription.close()
    subscription.close()

    assert registry.count_open_subscriptions() == 0


def test_a_closed_subscription_receives_nothing_and_refuses_to_wait() -> None:
    registry = SubscriberRegistry()
    subscription = registry.register_subscription(document_id=7, user_id=1)
    subscription.close()

    registry.deliver_event(7, CommentDeleted(comment_id=1))

    with pytest.raises(EventSubscriptionClosedError):
        subscription.wait_for_next_event(_NO_WAIT)


def test_closing_a_subscription_wakes_a_reader_that_is_waiting() -> None:
    registry = SubscriberRegistry()
    subscription = registry.register_subscription(document_id=7, user_id=1)
    threading.Timer(0.05, subscription.close).start()

    with pytest.raises(EventSubscriptionClosedError):
        subscription.wait_for_next_event(_TIMEOUT_IN_SECONDS)


def test_events_queued_before_closing_are_dropped() -> None:
    registry = SubscriberRegistry()
    subscription = registry.register_subscription(document_id=7, user_id=1)
    registry.deliver_event(7, CommentDeleted(comment_id=1))

    subscription.close()

    with pytest.raises(EventSubscriptionClosedError):
        subscription.wait_for_next_event(_NO_WAIT)


def test_a_subscription_that_falls_too_far_behind_is_closed() -> None:
    registry = SubscriberRegistry(maximum_pending_events=2)
    slow_reader = registry.register_subscription(document_id=7, user_id=1)

    for comment_id in (1, 2, 3):
        registry.deliver_event(7, CommentDeleted(comment_id))

    assert registry.count_open_subscriptions() == 0
    with pytest.raises(EventSubscriptionClosedError):
        slow_reader.wait_for_next_event(_NO_WAIT)


def test_a_slow_subscription_does_not_stop_others_from_receiving_events() -> None:
    registry = SubscriberRegistry(maximum_pending_events=1)
    registry.register_subscription(document_id=7, user_id=1)
    attentive_reader = registry.register_subscription(document_id=7, user_id=2)

    registry.deliver_event(7, CommentDeleted(comment_id=1))
    assert attentive_reader.wait_for_next_event(_NO_WAIT) == CommentDeleted(comment_id=1)
    registry.deliver_event(7, CommentDeleted(comment_id=2))

    assert attentive_reader.wait_for_next_event(_NO_WAIT) == CommentDeleted(comment_id=2)


def test_closing_all_subscriptions_closes_every_document() -> None:
    registry = SubscriberRegistry()
    on_first_document = registry.register_subscription(document_id=7, user_id=1)
    on_second_document = registry.register_subscription(document_id=8, user_id=1)

    registry.close_all_subscriptions()

    assert registry.count_open_subscriptions() == 0
    for subscription in (on_first_document, on_second_document):
        with pytest.raises(EventSubscriptionClosedError):
            subscription.wait_for_next_event(_NO_WAIT)


def test_subscriptions_can_be_opened_closed_and_fed_from_many_threads_at_once() -> None:
    """A smoke test for the registry's locking: it must neither lose a subscription nor
    deadlock when closing (which calls back into the registry) overlaps delivering."""
    registry = SubscriberRegistry()
    thread_count = 8
    rounds_per_thread = 200

    def open_deliver_and_close(user_id: int) -> None:
        for _ in range(rounds_per_thread):
            subscription = registry.register_subscription(document_id=7, user_id=user_id)
            registry.deliver_event(7, CommentDeleted(comment_id=user_id))
            subscription.close()

    with ThreadPoolExecutor(max_workers=thread_count) as executor:
        futures = [
            executor.submit(open_deliver_and_close, user_id) for user_id in range(thread_count)
        ]
        for future in futures:
            future.result(timeout=_TIMEOUT_IN_SECONDS)

    assert registry.count_open_subscriptions() == 0
