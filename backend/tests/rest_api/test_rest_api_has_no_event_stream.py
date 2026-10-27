"""The event streams moved to the events service (spec section 12): the REST API no longer
serves them, so a proxy that mistakenly sent the stream path to it would get a clear 404 rather
than a stream that occupies one of its few threads."""

from flask.testing import FlaskClient

from tests.rest_api.document_requests import (
    DOCUMENTS_PATH,
    sign_up_user,
    upload_document_and_get_id,
)


def test_the_rest_api_answers_the_event_stream_path_with_a_json_404(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"Hello, world!")

    response = api_client.get(
        f"{DOCUMENTS_PATH}/{document_id}/events", headers=alice.authorization_headers
    )

    assert response.status_code == 404
    assert response.content_type == "application/json"
    assert response.get_json()["error"]["code"] == "not_found"
