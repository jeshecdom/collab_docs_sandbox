"""GET /documents/{id}/events, served by the events service under uvicorn and read with httpx.

Events travel the real route: a service of the REST API (Flask's test client) publishes inside
its transaction, PostgreSQL delivers the notification on commit, and the events service's
listener task puts it into the stream."""

import httpx
import pytest
from flask.testing import FlaskClient

from tests.events_service.running_service import (
    EventStream,
    RunningEventsService,
    StreamEndedError,
    open_event_stream,
    wait_until,
)
from tests.rest_api.comment_requests import patch_comment, post_comment, post_comment_and_get_id
from tests.rest_api.document_requests import (
    DOCUMENTS_PATH,
    SignedUpUser,
    delete_with,
    post_share,
    sign_up_user,
    upload_document_and_get_id,
)
from tests.rest_api.test_require_authentication import sign_token

pytestmark = pytest.mark.anyio

STREAM_OPENED_FRAME = ": stream opened"
HEARTBEAT_FRAME = ": heartbeat"
NOT_AN_EXISTING_DOCUMENT_ID = 999999
BEYOND_BIGINT = 2**63
SHORT_HEARTBEAT_INTERVAL_SECONDS = 0.1


def upload_shared_document(client: FlaskClient) -> tuple[SignedUpUser, SignedUpUser, int]:
    """Alice uploads a document with the text "Hello, world!" and shares it with bob."""
    alice = sign_up_user(client, "alice")
    bob = sign_up_user(client, "bob")
    document_id = upload_document_and_get_id(client, alice, "notes.txt", b"Hello, world!")
    assert post_share(client, alice, document_id, "bob").status_code == 201
    return alice, bob, document_id


async def open_stream_after_its_opening_comment(
    events_client: httpx.AsyncClient,
    events_service: RunningEventsService,
    user: SignedUpUser,
    document_id: int,
) -> EventStream:
    stream = await open_event_stream(events_client, events_service, user, document_id)
    assert await stream.read_frame() == STREAM_OPENED_FRAME
    return stream


# --- opening the stream ---


async def test_the_owner_opens_an_event_stream(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, _, document_id = upload_shared_document(api_client)

    stream = await open_event_stream(events_client, events_service, alice, document_id)

    assert await stream.read_frame() == STREAM_OPENED_FRAME


async def test_a_collaborator_opens_an_event_stream(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    _, bob, document_id = upload_shared_document(api_client)

    stream = await open_event_stream(events_client, events_service, bob, document_id)

    assert await stream.read_frame() == STREAM_OPENED_FRAME


async def test_the_response_declares_an_event_stream_that_nothing_may_cache_or_buffer(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    """Over real HTTP, to show the headers survive the server. The same headers are checked on
    the response object in `test_server_sent_events.py`."""
    alice, _, document_id = upload_shared_document(api_client)

    stream = await open_event_stream(events_client, events_service, alice, document_id)

    assert stream.headers["content-type"].startswith("text/event-stream")
    assert stream.headers["cache-control"] == "no-cache"
    assert stream.headers["x-accel-buffering"] == "no"


async def test_a_request_without_a_token_gets_401_missing_token(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    _, _, document_id = upload_shared_document(api_client)

    response = await events_client.get(events_service.events_url(document_id))

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "missing_token"


async def test_a_request_with_a_malformed_authorization_header_gets_401_missing_token(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    _, _, document_id = upload_shared_document(api_client)

    response = await events_client.get(
        events_service.events_url(document_id), headers={"Authorization": "Token abc"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "missing_token"


async def test_a_request_with_an_invalid_token_gets_401_invalid_token(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    _, _, document_id = upload_shared_document(api_client)

    response = await events_client.get(
        events_service.events_url(document_id), headers={"Authorization": "Bearer garbage"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


async def test_a_request_with_an_expired_token_gets_401_token_expired(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    _, _, document_id = upload_shared_document(api_client)
    expired_token = sign_token(
        {"sub": "1", "username": "alice", "iat": 1_000_000_000, "exp": 1_000_000_900}
    )

    response = await events_client.get(
        events_service.events_url(document_id),
        headers={"Authorization": f"Bearer {expired_token}"},
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "token_expired"


async def test_a_user_without_access_gets_404_document_not_found(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    _, _, document_id = upload_shared_document(api_client)
    carol = sign_up_user(api_client, "carol")

    response = await events_client.get(
        events_service.events_url(document_id), headers=carol.authorization_headers
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "document_not_found"


async def test_a_document_that_does_not_exist_gets_404_document_not_found(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = await events_client.get(
        events_service.events_url(NOT_AN_EXISTING_DOCUMENT_ID), headers=alice.authorization_headers
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "document_not_found"


async def test_an_id_beyond_the_database_range_gets_404_document_not_found(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = await events_client.get(
        events_service.events_url(BEYOND_BIGINT), headers=alice.authorization_headers
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "document_not_found"


async def test_an_id_that_is_not_a_number_gets_a_json_404_not_found(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = await events_client.get(
        f"{events_service.base_url}{DOCUMENTS_PATH}/abc/events",
        headers=alice.authorization_headers,
    )

    assert response.status_code == 404
    assert response.headers["content-type"] == "application/json"
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["message"]
    assert error["details"] == {}


async def test_a_path_the_events_service_does_not_serve_gets_a_json_404_not_found(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = await events_client.get(
        f"{events_service.base_url}{DOCUMENTS_PATH}", headers=alice.authorization_headers
    )

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


async def test_a_method_other_than_get_gets_a_json_405_listing_the_allowed_ones(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, _, document_id = upload_shared_document(api_client)

    response = await events_client.post(
        events_service.events_url(document_id), headers=alice.authorization_headers
    )

    assert response.status_code == 405
    assert response.headers["content-type"] == "application/json"
    assert response.json()["error"]["code"] == "method_not_allowed"
    assert {method.strip() for method in response.headers["allow"].split(",")} >= {"GET"}


async def test_a_refused_request_leaves_no_subscription_behind(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    _, _, document_id = upload_shared_document(api_client)
    carol = sign_up_user(api_client, "carol")

    await events_client.get(
        events_service.events_url(document_id), headers=carol.authorization_headers
    )

    assert events_service.count_open_subscriptions() == 0


# --- events arrive ---


async def test_a_new_comment_reaches_the_stream_of_another_viewer(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    owner_stream = await open_stream_after_its_opening_comment(
        events_client, events_service, alice, document_id
    )

    comment_id = post_comment_and_get_id(api_client, bob, document_id, 7, 12, "world", "Which?")

    event_name, data = await owner_stream.read_event()
    assert event_name == "comment.created"
    assert data["comment_id"] == comment_id
    assert data["document_id"] == document_id
    assert data["author"] == {
        "user_id": bob.user_id,
        "username": "bob",
        "participant_number": 1,
    }
    assert (data["start_offset"], data["end_offset"]) == (7, 12)
    assert data["selected_text"] == "world"
    assert data["body"] == "Which?"
    assert data["last_edited_at"] is None


async def test_the_author_receives_their_own_comment_on_the_stream_too(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    _, bob, document_id = upload_shared_document(api_client)
    own_stream = await open_stream_after_its_opening_comment(
        events_client, events_service, bob, document_id
    )

    comment_id = post_comment_and_get_id(api_client, bob, document_id, 0, 5, "Hello", "Hi")

    event_name, data = await own_stream.read_event()
    assert (event_name, data["comment_id"]) == ("comment.created", comment_id)


async def test_every_viewer_of_the_document_receives_the_event(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    streams = [
        await open_stream_after_its_opening_comment(
            events_client, events_service, viewer, document_id
        )
        for viewer in (alice, bob, alice)
    ]

    comment_id = post_comment_and_get_id(api_client, bob, document_id, 0, 5, "Hello", "Hi")

    for stream in streams:
        event_name, data = await stream.read_event()
        assert (event_name, data["comment_id"]) == ("comment.created", comment_id)


async def test_an_edit_and_a_deletion_reach_the_stream(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    stream = await open_stream_after_its_opening_comment(
        events_client, events_service, bob, document_id
    )
    comment_id = post_comment_and_get_id(api_client, alice, document_id, 0, 5, "Hello", "Before")
    assert (await stream.read_event())[0] == "comment.created"

    assert patch_comment(api_client, alice, document_id, comment_id, "After").status_code == 200
    updated_name, updated_data = await stream.read_event()
    delete_response = delete_with(
        api_client, alice, f"{DOCUMENTS_PATH}/{document_id}/comments/{comment_id}"
    )
    deleted_name, deleted_data = await stream.read_event()

    assert delete_response.status_code == 204
    assert updated_name == "comment.updated"
    assert updated_data["body"] == "After"
    assert updated_data["last_edited_by"] == {"user_id": alice.user_id, "username": "alice"}
    assert (deleted_name, deleted_data) == ("comment.deleted", {"comment_id": comment_id})


async def test_a_comment_on_another_document_does_not_reach_the_stream(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    other_document_id = upload_document_and_get_id(api_client, alice, "other.txt", b"Other text")
    assert post_share(api_client, alice, other_document_id, "bob").status_code == 201
    stream = await open_stream_after_its_opening_comment(
        events_client, events_service, alice, document_id
    )

    post_comment(api_client, bob, other_document_id, 0, 5, "Other", "Elsewhere")
    comment_id = post_comment_and_get_id(api_client, bob, document_id, 0, 5, "Hello", "Here")

    # If the first comment had reached this stream it would be read first.
    assert (await stream.read_event())[1]["comment_id"] == comment_id


async def test_a_rejected_comment_sends_no_event(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    stream = await open_stream_after_its_opening_comment(
        events_client, events_service, alice, document_id
    )

    rejected = post_comment(api_client, bob, document_id, 0, 5, "Hello", "   ")
    comment_id = post_comment_and_get_id(api_client, bob, document_id, 0, 5, "Hello", "Valid")

    assert rejected.status_code == 400
    assert (await stream.read_event())[1]["comment_id"] == comment_id


async def test_an_idle_stream_receives_heartbeats(
    api_client: FlaskClient,
    events_service: RunningEventsService,
    events_client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The real interval is 20 seconds, too long to wait for in a test.
    monkeypatch.setattr(
        "app.events_service.events_endpoint._HEARTBEAT_INTERVAL_SECONDS",
        SHORT_HEARTBEAT_INTERVAL_SECONDS,
    )
    alice, _, document_id = upload_shared_document(api_client)
    stream = await open_stream_after_its_opening_comment(
        events_client, events_service, alice, document_id
    )

    assert await stream.read_frame() == HEARTBEAT_FRAME
    assert await stream.read_frame() == HEARTBEAT_FRAME


# --- streams that end ---


async def test_deleting_the_document_sends_document_deleted_and_ends_every_stream(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    owner_stream = await open_stream_after_its_opening_comment(
        events_client, events_service, alice, document_id
    )
    collaborator_stream = await open_stream_after_its_opening_comment(
        events_client, events_service, bob, document_id
    )

    assert delete_with(api_client, alice, f"{DOCUMENTS_PATH}/{document_id}").status_code == 204

    for stream in (owner_stream, collaborator_stream):
        assert await stream.read_event() == ("document.deleted", {"document_id": document_id})
        await stream.wait_until_closed_by_server()
    await wait_until(
        lambda: events_service.count_open_subscriptions() == 0, "all subscriptions released"
    )


async def test_deleting_a_document_does_not_touch_the_streams_of_other_documents(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, bob, deleted_document_id = upload_shared_document(api_client)
    other_document_id = upload_document_and_get_id(api_client, alice, "other.txt", b"Other text")
    assert post_share(api_client, alice, other_document_id, "bob").status_code == 201
    streams_of_deleted_document = [
        await open_stream_after_its_opening_comment(
            events_client, events_service, viewer, deleted_document_id
        )
        for viewer in (alice, bob)
    ]
    streams_of_other_document = [
        await open_stream_after_its_opening_comment(
            events_client, events_service, viewer, other_document_id
        )
        for viewer in (alice, bob)
    ]

    assert (
        delete_with(api_client, alice, f"{DOCUMENTS_PATH}/{deleted_document_id}").status_code == 204
    )

    for stream in streams_of_deleted_document:
        assert await stream.read_event() == (
            "document.deleted",
            {"document_id": deleted_document_id},
        )
        await stream.wait_until_closed_by_server()
    # The streams of the other document are still open and have heard nothing yet: the next
    # thing they receive is the comment below, not a deletion.
    comment_id = post_comment_and_get_id(
        api_client, alice, other_document_id, 0, 5, "Other", "Still here"
    )
    for stream in streams_of_other_document:
        event_name, data = await stream.read_event()
        assert (event_name, data["comment_id"]) == ("comment.created", comment_id)
    assert events_service.count_open_subscriptions() == len(streams_of_other_document)


async def test_revoking_access_ends_only_the_streams_of_the_revoked_user(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    owner_stream = await open_stream_after_its_opening_comment(
        events_client, events_service, alice, document_id
    )
    revoked_stream = await open_stream_after_its_opening_comment(
        events_client, events_service, bob, document_id
    )
    second_revoked_stream = await open_stream_after_its_opening_comment(
        events_client, events_service, bob, document_id
    )

    revoke_response = delete_with(
        api_client, alice, f"{DOCUMENTS_PATH}/{document_id}/shares/{bob.user_id}"
    )

    assert revoke_response.status_code == 204
    for stream in (revoked_stream, second_revoked_stream):
        assert await stream.read_event() == ("access.revoked", {"document_id": document_id})
        await stream.wait_until_closed_by_server()
    # The owner's stream is still open and receives what happens next.
    comment_id = post_comment_and_get_id(api_client, alice, document_id, 0, 5, "Hello", "Still on")
    assert (await owner_stream.read_event())[1]["comment_id"] == comment_id
    await wait_until(
        lambda: events_service.count_open_subscriptions() == 1, "only the owner's stream is left"
    )


async def test_revoking_access_to_a_document_does_not_touch_the_streams_of_other_documents(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    """Bob loses access to the first document only, so his stream on the second one, which is
    still shared with him, must stay open, and so must the streams of the owner."""
    alice, bob, revoked_document_id = upload_shared_document(api_client)
    other_document_id = upload_document_and_get_id(api_client, alice, "other.txt", b"Other text")
    assert post_share(api_client, alice, other_document_id, "bob").status_code == 201
    owner_stream_of_revoked_document = await open_stream_after_its_opening_comment(
        events_client, events_service, alice, revoked_document_id
    )
    bob_stream_of_revoked_document = await open_stream_after_its_opening_comment(
        events_client, events_service, bob, revoked_document_id
    )
    owner_stream_of_other_document = await open_stream_after_its_opening_comment(
        events_client, events_service, alice, other_document_id
    )
    bob_stream_of_other_document = await open_stream_after_its_opening_comment(
        events_client, events_service, bob, other_document_id
    )

    revoke_response = delete_with(
        api_client, alice, f"{DOCUMENTS_PATH}/{revoked_document_id}/shares/{bob.user_id}"
    )

    assert revoke_response.status_code == 204
    assert await bob_stream_of_revoked_document.read_event() == (
        "access.revoked",
        {"document_id": revoked_document_id},
    )
    await bob_stream_of_revoked_document.wait_until_closed_by_server()
    # The three other streams are still open and have heard nothing: the next thing each of
    # them receives is the comment posted on its own document, not a revocation.
    comment_on_revoked_document = post_comment_and_get_id(
        api_client, alice, revoked_document_id, 0, 5, "Hello", "Owner only now"
    )
    comment_on_other_document = post_comment_and_get_id(
        api_client, alice, other_document_id, 0, 5, "Other", "Both still see this"
    )
    for stream, comment_id in (
        (owner_stream_of_revoked_document, comment_on_revoked_document),
        (owner_stream_of_other_document, comment_on_other_document),
        (bob_stream_of_other_document, comment_on_other_document),
    ):
        event_name, data = await stream.read_event()
        assert (event_name, data["comment_id"]) == ("comment.created", comment_id)
    assert events_service.count_open_subscriptions() == 3


async def test_a_revoked_collaborator_cannot_open_a_new_stream(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    delete_with(api_client, alice, f"{DOCUMENTS_PATH}/{document_id}/shares/{bob.user_id}")

    response = await events_client.get(
        events_service.events_url(document_id), headers=bob.authorization_headers
    )

    assert response.status_code == 404


async def test_a_client_that_closes_its_connection_releases_its_subscription_at_once(
    api_client: FlaskClient,
    events_service: RunningEventsService,
    events_client: httpx.AsyncClient,
) -> None:
    """Not at the next heartbeat: the heartbeat interval here is 20 seconds, and `wait_until`
    gives up long before that."""
    alice, _, document_id = upload_shared_document(api_client)
    stream = await open_stream_after_its_opening_comment(
        events_client, events_service, alice, document_id
    )
    assert events_service.count_open_subscriptions() == 1

    await stream.close()

    await wait_until(
        lambda: events_service.count_open_subscriptions() == 0, "the subscription is released"
    )


async def test_stopping_the_service_breaks_the_streams_still_open_after_its_grace_period(
    api_client: FlaskClient, events_service: RunningEventsService, events_client: httpx.AsyncClient
) -> None:
    alice, _, document_id = upload_shared_document(api_client)
    stream = await open_stream_after_its_opening_comment(
        events_client, events_service, alice, document_id
    )

    events_service.server.should_exit = True

    # uvicorn waits for open streams to finish, then cancels them, which cuts the connection in
    # the middle of the response. The client reads that as a failed connection and reconnects to
    # the next process, refetching the comments, exactly as it does after a crash.
    with pytest.raises((StreamEndedError, httpx.RemoteProtocolError)):
        await stream.read_frame()
    await wait_until(
        lambda: events_service.count_open_subscriptions() == 0, "the subscription is released"
    )
