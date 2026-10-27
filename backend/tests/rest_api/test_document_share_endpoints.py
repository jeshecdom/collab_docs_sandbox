import re

import pytest
from flask.testing import FlaskClient

from tests.rest_api.document_requests import (
    DOCUMENTS_PATH,
    delete_with,
    get_with,
    post_share,
    sign_up_user,
    upload_document_and_get_id,
)

TIMESTAMP_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
NOT_AN_EXISTING_DOCUMENT_ID = 999999
NOT_AN_EXISTING_USER_ID = 999999


def shares_path(document_id: int) -> str:
    return f"{DOCUMENTS_PATH}/{document_id}/shares"


# --- POST /documents/{id}/shares ---


def test_sharing_returns_201_with_the_share_and_gives_the_user_access(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = post_share(api_client, alice, document_id, "bob")

    assert response.status_code == 201
    body = response.get_json()
    assert set(body) == {"user", "shared_at"}
    assert body["user"] == {"user_id": bob.user_id, "username": "bob"}
    assert TIMESTAMP_PATTERN.fullmatch(body["shared_at"])
    assert get_with(api_client, bob, f"{DOCUMENTS_PATH}/{document_id}").status_code == 200


def test_the_username_is_matched_ignoring_case_and_returned_as_stored(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")
    sign_up_user(api_client, "Bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = post_share(api_client, alice, document_id, "bOB")

    assert response.status_code == 201
    assert response.get_json()["user"]["username"] == "Bob"


@pytest.mark.parametrize("unknown_username", ["nobody", "", "bad name", "x" * 50])
def test_sharing_with_an_unknown_username_returns_400_unknown_username(
    api_client: FlaskClient, unknown_username: str
) -> None:
    alice = sign_up_user(api_client, "alice")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = post_share(api_client, alice, document_id, unknown_username)

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "unknown_username"


def test_sharing_with_a_username_containing_a_nul_character_is_not_a_server_error(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = post_share(api_client, alice, document_id, "bob\x00")

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "unknown_username"


def test_sharing_with_the_owner_returns_400_cannot_share_with_owner(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = post_share(api_client, alice, document_id, "ALICE")

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "cannot_share_with_owner"


def test_sharing_twice_returns_409_already_shared(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    sign_up_user(api_client, "bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")
    post_share(api_client, alice, document_id, "bob")

    response = post_share(api_client, alice, document_id, "bob")

    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "already_shared"


@pytest.mark.parametrize(
    "invalid_body",
    [{}, {"username": 5}, {"username": None}, ["bob"], "bob"],
)
def test_a_share_body_without_a_text_username_returns_400_invalid_request_body(
    api_client: FlaskClient, invalid_body: object
) -> None:
    alice = sign_up_user(api_client, "alice")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = api_client.post(
        shares_path(document_id), json=invalid_body, headers=alice.authorization_headers
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_request_body"


def test_a_collaborator_sharing_returns_403_not_allowed(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    sign_up_user(api_client, "carol")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")
    post_share(api_client, alice, document_id, "bob")

    response = post_share(api_client, bob, document_id, "carol")

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "not_allowed"


def test_sharing_without_access_to_the_document_returns_404(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    carol = sign_up_user(api_client, "carol")
    sign_up_user(api_client, "bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = post_share(api_client, carol, document_id, "bob")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


# --- GET /documents/{id}/shares ---


def test_the_owner_lists_the_collaborators_with_the_share_dates(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    carol = sign_up_user(api_client, "carol")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")
    post_share(api_client, alice, document_id, "bob")
    post_share(api_client, alice, document_id, "carol")

    response = get_with(api_client, alice, shares_path(document_id))

    assert response.status_code == 200
    shares = response.get_json()["shares"]
    assert [share["user"] for share in shares] == [
        {"user_id": bob.user_id, "username": "bob"},
        {"user_id": carol.user_id, "username": "carol"},
    ]
    assert all(TIMESTAMP_PATTERN.fullmatch(share["shared_at"]) for share in shares)


def test_a_document_without_collaborators_lists_no_shares(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = get_with(api_client, alice, shares_path(document_id))

    assert response.status_code == 200
    assert response.get_json() == {"shares": []}


def test_a_collaborator_listing_the_shares_returns_403(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")
    post_share(api_client, alice, document_id, "bob")

    response = get_with(api_client, bob, shares_path(document_id))

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "not_allowed"


def test_listing_the_shares_without_access_to_the_document_returns_404(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")
    carol = sign_up_user(api_client, "carol")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = get_with(api_client, carol, shares_path(document_id))

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


# --- DELETE /documents/{id}/shares/{user_id} ---


def test_revoking_returns_204_and_removes_the_access(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")
    post_share(api_client, alice, document_id, "bob")

    response = delete_with(api_client, alice, f"{shares_path(document_id)}/{bob.user_id}")

    assert response.status_code == 204
    assert response.get_data() == b""
    assert get_with(api_client, bob, f"{DOCUMENTS_PATH}/{document_id}").status_code == 404
    assert get_with(api_client, alice, shares_path(document_id)).get_json() == {"shares": []}
    assert get_with(api_client, bob, DOCUMENTS_PATH).get_json()["shared_documents"] == []


def test_revoking_a_user_who_has_no_share_returns_204(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = delete_with(api_client, alice, f"{shares_path(document_id)}/{bob.user_id}")

    assert response.status_code == 204


@pytest.mark.parametrize("user_id", [NOT_AN_EXISTING_USER_ID, 0, 2**70])
def test_revoking_a_user_id_that_does_not_exist_returns_204(
    api_client: FlaskClient, user_id: int
) -> None:
    alice = sign_up_user(api_client, "alice")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = delete_with(api_client, alice, f"{shares_path(document_id)}/{user_id}")

    assert response.status_code == 204


def test_a_collaborator_revoking_returns_403(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")
    post_share(api_client, alice, document_id, "bob")

    response = delete_with(api_client, bob, f"{shares_path(document_id)}/{bob.user_id}")

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "not_allowed"
    assert get_with(api_client, bob, f"{DOCUMENTS_PATH}/{document_id}").status_code == 200


def test_revoking_without_access_to_the_document_returns_404(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    carol = sign_up_user(api_client, "carol")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = delete_with(api_client, carol, f"{shares_path(document_id)}/{carol.user_id}")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


def test_revoking_on_a_document_that_does_not_exist_returns_404(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")

    response = delete_with(
        api_client, alice, f"{shares_path(NOT_AN_EXISTING_DOCUMENT_ID)}/{alice.user_id}"
    )

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"
