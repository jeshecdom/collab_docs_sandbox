"""GET /documents/{id}/events through the Flask test client and the real database.

The test client does not buffer a streaming response, so each test reads the stream chunk by
chunk. Events travel the real route: a service publishes inside its transaction, PostgreSQL
delivers the notification on commit, and the app's listener thread puts it into the stream."""

import json
from collections.abc import Iterator

import pytest
from flask import Flask
from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from app.container import ApplicationContainer
from app.controllers.application_container_access import CONTAINER_EXTENSION_KEY
from tests.api.comment_requests import patch_comment, post_comment, post_comment_and_get_id
from tests.api.document_requests import (
    DOCUMENTS_PATH,
    SignedUpUser,
    delete_with,
    get_with,
    post_share,
    sign_up_user,
    upload_document_and_get_id,
)

STREAM_OPENED_CHUNK = ": stream opened\n\n"
NOT_AN_EXISTING_DOCUMENT_ID = 999999
BEYOND_BIGINT = 2**63


def events_path(document_id: int) -> str:
    return f"{DOCUMENTS_PATH}/{document_id}/events"


def open_stream(client: FlaskClient, user: SignedUpUser, document_id: int) -> TestResponse:
    response = client.get(events_path(document_id), headers=user.authorization_headers)
    assert response.status_code == 200
    return response


def read_chunk(stream: TestResponse) -> str:
    """The next piece of the stream; blocks until the server writes it."""
    chunks: Iterator[bytes | str] = iter(stream.response)
    chunk = next(chunks)
    return chunk.decode("utf-8") if isinstance(chunk, bytes) else chunk


def read_event(stream: TestResponse) -> tuple[str, dict[str, object]]:
    text = read_chunk(stream)
    event_line, data_line, _ = text.split("\n", 2)
    assert text.endswith("\n\n")
    return event_line.removeprefix("event: "), json.loads(data_line.removeprefix("data: "))


def open_and_skip_the_opening_comment(
    client: FlaskClient, user: SignedUpUser, document_id: int
) -> TestResponse:
    stream = open_stream(client, user, document_id)
    assert read_chunk(stream) == STREAM_OPENED_CHUNK
    return stream


def count_open_subscriptions(flask_app: Flask) -> int:
    container: ApplicationContainer = flask_app.extensions[CONTAINER_EXTENSION_KEY]
    return container.event_broadcaster.count_open_subscriptions()


def upload_shared_document(client: FlaskClient) -> tuple[SignedUpUser, SignedUpUser, int]:
    """Alice uploads a document with the text "Hello, world!" and shares it with bob."""
    alice = sign_up_user(client, "alice")
    bob = sign_up_user(client, "bob")
    document_id = upload_document_and_get_id(client, alice, "notes.txt", b"Hello, world!")
    assert post_share(client, alice, document_id, "bob").status_code == 201
    return alice, bob, document_id


# --- opening the stream ---


def test_the_owner_opens_an_event_stream(api_client: FlaskClient) -> None:
    alice, _, document_id = upload_shared_document(api_client)

    response = open_stream(api_client, alice, document_id)

    assert response.mimetype == "text/event-stream"
    assert response.headers["Cache-Control"] == "no-cache"
    assert read_chunk(response) == STREAM_OPENED_CHUNK
    response.close()


def test_a_collaborator_opens_an_event_stream(api_client: FlaskClient) -> None:
    _, bob, document_id = upload_shared_document(api_client)

    response = open_stream(api_client, bob, document_id)

    assert read_chunk(response) == STREAM_OPENED_CHUNK
    response.close()


def test_a_user_without_access_gets_404_document_not_found(api_client: FlaskClient) -> None:
    _, _, document_id = upload_shared_document(api_client)
    carol = sign_up_user(api_client, "carol")

    response = get_with(api_client, carol, events_path(document_id))

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


def test_a_document_that_does_not_exist_gets_404_document_not_found(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = get_with(api_client, alice, events_path(NOT_AN_EXISTING_DOCUMENT_ID))

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


def test_an_id_beyond_the_database_range_gets_404_document_not_found(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = get_with(api_client, alice, events_path(BEYOND_BIGINT))

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


def test_a_refused_request_leaves_no_subscription_behind(
    api_client: FlaskClient, flask_app: Flask
) -> None:
    _, _, document_id = upload_shared_document(api_client)
    carol = sign_up_user(api_client, "carol")

    get_with(api_client, carol, events_path(document_id))

    assert count_open_subscriptions(flask_app) == 0


def test_a_method_other_than_get_gets_405(api_client: FlaskClient) -> None:
    alice, _, document_id = upload_shared_document(api_client)

    response = api_client.post(events_path(document_id), headers=alice.authorization_headers)

    assert response.status_code == 405
    assert response.get_json()["error"]["code"] == "method_not_allowed"


# --- events arrive ---


def test_a_new_comment_reaches_the_stream_of_another_viewer(api_client: FlaskClient) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    owner_stream = open_and_skip_the_opening_comment(api_client, alice, document_id)

    comment_id = post_comment_and_get_id(api_client, bob, document_id, 7, 12, "world", "Which?")

    event_name, data = read_event(owner_stream)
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
    owner_stream.close()


def test_the_author_receives_their_own_comment_on_the_stream_too(
    api_client: FlaskClient,
) -> None:
    _, bob, document_id = upload_shared_document(api_client)
    own_stream = open_and_skip_the_opening_comment(api_client, bob, document_id)

    comment_id = post_comment_and_get_id(api_client, bob, document_id, 0, 5, "Hello", "Hi")

    event_name, data = read_event(own_stream)
    assert (event_name, data["comment_id"]) == ("comment.created", comment_id)
    own_stream.close()


def test_an_edit_and_a_deletion_reach_the_stream(api_client: FlaskClient) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    stream = open_and_skip_the_opening_comment(api_client, bob, document_id)
    comment_id = post_comment_and_get_id(api_client, alice, document_id, 0, 5, "Hello", "Before")
    assert read_event(stream)[0] == "comment.created"

    assert patch_comment(api_client, alice, document_id, comment_id, "After").status_code == 200
    updated_name, updated_data = read_event(stream)
    delete_response = delete_with(
        api_client, alice, f"{DOCUMENTS_PATH}/{document_id}/comments/{comment_id}"
    )
    deleted_name, deleted_data = read_event(stream)

    assert delete_response.status_code == 204
    assert updated_name == "comment.updated"
    assert updated_data["body"] == "After"
    assert updated_data["last_edited_by"] == {"user_id": alice.user_id, "username": "alice"}
    assert (deleted_name, deleted_data) == ("comment.deleted", {"comment_id": comment_id})
    stream.close()


def test_a_comment_on_another_document_does_not_reach_the_stream(api_client: FlaskClient) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    other_document_id = upload_document_and_get_id(api_client, alice, "other.txt", b"Other text")
    assert post_share(api_client, alice, other_document_id, "bob").status_code == 201
    stream = open_and_skip_the_opening_comment(api_client, alice, document_id)

    post_comment(api_client, bob, other_document_id, 0, 5, "Other", "Elsewhere")
    comment_id = post_comment_and_get_id(api_client, bob, document_id, 0, 5, "Hello", "Here")

    # If the first comment had reached this stream it would be read first.
    assert read_event(stream)[1]["comment_id"] == comment_id
    stream.close()


def test_a_rejected_comment_sends_no_event(api_client: FlaskClient) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    stream = open_and_skip_the_opening_comment(api_client, alice, document_id)

    rejected = post_comment(api_client, bob, document_id, 0, 5, "Hello", "   ")
    comment_id = post_comment_and_get_id(api_client, bob, document_id, 0, 5, "Hello", "Valid")

    assert rejected.status_code == 400
    assert read_event(stream)[1]["comment_id"] == comment_id
    stream.close()


# --- streams that end ---


def test_deleting_the_document_sends_document_deleted_and_ends_every_stream(
    api_client: FlaskClient, flask_app: Flask
) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    owner_stream = open_and_skip_the_opening_comment(api_client, alice, document_id)
    collaborator_stream = open_and_skip_the_opening_comment(api_client, bob, document_id)

    assert delete_with(api_client, alice, f"{DOCUMENTS_PATH}/{document_id}").status_code == 204

    for stream in (owner_stream, collaborator_stream):
        assert read_event(stream) == ("document.deleted", {"document_id": document_id})
        with pytest.raises(StopIteration):
            read_chunk(stream)
    assert count_open_subscriptions(flask_app) == 0


def test_revoking_access_ends_only_the_streams_of_the_revoked_user(
    api_client: FlaskClient, flask_app: Flask
) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    owner_stream = open_and_skip_the_opening_comment(api_client, alice, document_id)
    revoked_stream = open_and_skip_the_opening_comment(api_client, bob, document_id)
    second_revoked_stream = open_and_skip_the_opening_comment(api_client, bob, document_id)

    revoke_response = delete_with(
        api_client, alice, f"{DOCUMENTS_PATH}/{document_id}/shares/{bob.user_id}"
    )

    assert revoke_response.status_code == 204
    for stream in (revoked_stream, second_revoked_stream):
        assert read_event(stream) == ("access.revoked", {"document_id": document_id})
        with pytest.raises(StopIteration):
            read_chunk(stream)
    # The owner's stream is still open and receives what happens next.
    comment_id = post_comment_and_get_id(api_client, alice, document_id, 0, 5, "Hello", "Still on")
    assert read_event(owner_stream)[1]["comment_id"] == comment_id
    assert count_open_subscriptions(flask_app) == 1
    owner_stream.close()


def test_a_revoked_collaborator_cannot_open_a_new_stream(api_client: FlaskClient) -> None:
    alice, bob, document_id = upload_shared_document(api_client)
    delete_with(api_client, alice, f"{DOCUMENTS_PATH}/{document_id}/shares/{bob.user_id}")

    response = get_with(api_client, bob, events_path(document_id))

    assert response.status_code == 404


def test_closing_the_response_releases_the_subscription(
    api_client: FlaskClient, flask_app: Flask
) -> None:
    """What the web server does when the client closes the connection."""
    alice, _, document_id = upload_shared_document(api_client)
    stream = open_and_skip_the_opening_comment(api_client, alice, document_id)
    assert count_open_subscriptions(flask_app) == 1

    stream.close()

    assert count_open_subscriptions(flask_app) == 0
