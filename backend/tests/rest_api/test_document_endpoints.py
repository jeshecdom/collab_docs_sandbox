import dataclasses
import io
import re

import pytest
from flask.testing import FlaskClient

from app.rest_api import create_app
from app.settings import Settings
from tests.rest_api.document_requests import (
    DOCUMENTS_PATH,
    delete_with,
    get_with,
    post_share,
    sign_up_user,
    upload_document,
    upload_document_and_get_id,
)

TIMESTAMP_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
NOT_AN_EXISTING_DOCUMENT_ID = 999999


# --- POST /documents ---


def test_uploading_a_file_returns_201_with_the_document_summary(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")

    response = upload_document(api_client, alice, "meeting-notes.txt", b"Hello")

    assert response.status_code == 201
    body = response.get_json()
    assert set(body) == {"document_id", "title", "owner", "created_at", "comment_count"}
    assert body["title"] == "meeting-notes.txt"
    assert body["owner"] == {"user_id": alice.user_id, "username": "alice"}
    assert body["comment_count"] == 0
    assert TIMESTAMP_PATTERN.fullmatch(body["created_at"])


@pytest.mark.parametrize(
    ("filename", "content", "expected_code", "expected_details"),
    [
        ("notes.md", b"text", "invalid_file_type", {}),
        ("a" * 252 + ".txt", b"text", "filename_too_long", {"length": 256, "max_length": 255}),
        ("notes.txt", b"\xff\xfe", "invalid_encoding", {}),
        ("notes.txt", b"", "empty_file", {}),
        (
            "notes.txt",
            b"\n".join([b"line"] * 1001),
            "too_many_lines",
            {"line_count": 1001, "max_lines": 1000},
        ),
        (
            "notes.txt",
            b"short\n" + b"x" * 501,
            "line_too_long",
            {"line_number": 2, "length": 501, "max_length": 500},
        ),
    ],
)
def test_an_invalid_upload_returns_400_with_the_specific_code(
    api_client: FlaskClient,
    filename: str,
    content: bytes,
    expected_code: str,
    expected_details: dict[str, int],
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = upload_document(api_client, alice, filename, content)

    assert response.status_code == 400
    error = response.get_json()["error"]
    assert error["code"] == expected_code
    assert error["details"] == expected_details
    assert error["message"]
    assert get_with(api_client, alice, DOCUMENTS_PATH).get_json()["owned_documents"] == []


def test_a_line_of_500_emoji_is_accepted_and_501_is_rejected(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")

    accepted = upload_document(api_client, alice, "emoji.txt", ("\U0001f600" * 500).encode())
    rejected = upload_document(api_client, alice, "emoji.txt", ("\U0001f600" * 501).encode())

    assert accepted.status_code == 201
    assert rejected.status_code == 400
    assert rejected.get_json()["error"]["code"] == "line_too_long"


def test_an_upload_larger_than_the_limit_returns_413_file_too_large(
    test_settings: Settings,
) -> None:
    settings_with_small_limit = dataclasses.replace(test_settings, max_upload_bytes=1000)
    client = create_app(settings_with_small_limit).test_client()
    alice = sign_up_user(client, "alice")

    response = upload_document(client, alice, "big.txt", b"x" * 5000)

    assert response.status_code == 413
    error = response.get_json()["error"]
    assert error["code"] == "file_too_large"
    assert error["details"] == {"max_bytes": 1000}


def test_a_request_without_the_file_field_returns_400_invalid_request_body(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = api_client.post(
        DOCUMENTS_PATH,
        data={"not_file": (io.BytesIO(b"text"), "notes.txt")},
        content_type="multipart/form-data",
        headers=alice.authorization_headers,
    )

    assert response.status_code == 400
    error = response.get_json()["error"]
    assert error["code"] == "invalid_request_body"
    assert error["details"] == {"fields": ["file"]}


def test_a_text_field_named_file_is_not_a_file_upload(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")

    response = api_client.post(
        DOCUMENTS_PATH,
        data={"file": "just text"},
        content_type="multipart/form-data",
        headers=alice.authorization_headers,
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_request_body"


def test_a_json_body_instead_of_a_file_returns_400_invalid_request_body(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = api_client.post(
        DOCUMENTS_PATH, json={"file": "notes.txt"}, headers=alice.authorization_headers
    )

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_request_body"


# --- GET /documents ---


def test_the_lists_are_empty_for_a_new_user(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")

    response = get_with(api_client, alice, DOCUMENTS_PATH)

    assert response.status_code == 200
    assert response.get_json() == {"owned_documents": [], "shared_documents": []}


def test_the_lists_separate_owned_and_shared_documents_with_owner_and_count(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    own_id = upload_document_and_get_id(api_client, bob, "bobs.txt", b"text")
    shared_id = upload_document_and_get_id(api_client, alice, "alices.txt", b"text")
    upload_document_and_get_id(api_client, alice, "private.txt", b"text")
    assert post_share(api_client, alice, shared_id, "bob").status_code == 201

    body = get_with(api_client, bob, DOCUMENTS_PATH).get_json()

    assert [(d["document_id"], d["title"]) for d in body["owned_documents"]] == [
        (own_id, "bobs.txt")
    ]
    assert [(d["document_id"], d["title"]) for d in body["shared_documents"]] == [
        (shared_id, "alices.txt")
    ]
    shared = body["shared_documents"][0]
    assert shared["owner"] == {"user_id": alice.user_id, "username": "alice"}
    assert shared["comment_count"] == 0
    assert TIMESTAMP_PATTERN.fullmatch(shared["created_at"])


def test_the_owned_list_shows_the_newest_document_first(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    older_id = upload_document_and_get_id(api_client, alice, "older.txt", b"text")
    newer_id = upload_document_and_get_id(api_client, alice, "newer.txt", b"text")

    body = get_with(api_client, alice, DOCUMENTS_PATH).get_json()

    assert [d["document_id"] for d in body["owned_documents"]] == [newer_id, older_id]


# --- GET /documents/{id} ---


def test_the_owner_gets_the_detail_with_all_permissions(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")

    response = get_with(api_client, alice, f"{DOCUMENTS_PATH}/{document_id}")

    assert response.status_code == 200
    body = response.get_json()
    assert body["document_id"] == document_id
    assert body["title"] == "notes.txt"
    assert body["owner"] == {"user_id": alice.user_id, "username": "alice"}
    assert body["comment_count"] == 0
    assert body["my_permissions"] == {
        "can_share": True,
        "can_delete_document": True,
        "can_moderate_comments": True,
    }


def test_a_collaborator_gets_the_detail_without_owner_permissions(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")
    post_share(api_client, alice, document_id, "bob")

    response = get_with(api_client, bob, f"{DOCUMENTS_PATH}/{document_id}")

    assert response.status_code == 200
    assert response.get_json()["my_permissions"] == {
        "can_share": False,
        "can_delete_document": False,
        "can_moderate_comments": False,
    }


def test_a_user_without_access_gets_404_document_not_found(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    carol = sign_up_user(api_client, "carol")
    document_id = upload_document_and_get_id(api_client, alice, "private.txt", b"text")

    response = get_with(api_client, carol, f"{DOCUMENTS_PATH}/{document_id}")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


def test_a_missing_document_gets_the_same_404_as_one_without_access(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")
    carol = sign_up_user(api_client, "carol")
    document_id = upload_document_and_get_id(api_client, alice, "private.txt", b"text")

    without_access = get_with(api_client, carol, f"{DOCUMENTS_PATH}/{document_id}")
    missing = get_with(api_client, carol, f"{DOCUMENTS_PATH}/{NOT_AN_EXISTING_DOCUMENT_ID}")

    assert missing.status_code == without_access.status_code == 404
    assert missing.get_json() == without_access.get_json()


def test_an_id_too_large_for_the_database_gets_404_instead_of_an_error(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = get_with(api_client, alice, f"{DOCUMENTS_PATH}/{2**70}")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


# --- GET /documents/{id}/content ---


def test_the_content_is_returned_as_utf_8_plain_text_exactly_as_stored(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")
    uploaded_text = "  Café \U0001f600\r\n\tSecond line\rThird\n"
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", uploaded_text.encode())

    response = get_with(api_client, alice, f"{DOCUMENTS_PATH}/{document_id}/content")

    assert response.status_code == 200
    assert response.headers["Content-Type"] == "text/plain; charset=utf-8"
    assert response.get_data() == "  Café \U0001f600\n\tSecond line\nThird\n".encode()


def test_a_collaborator_can_read_the_content(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"shared text")
    post_share(api_client, alice, document_id, "bob")

    response = get_with(api_client, bob, f"{DOCUMENTS_PATH}/{document_id}/content")

    assert response.status_code == 200
    assert response.get_data(as_text=True) == "shared text"


def test_a_user_without_access_gets_404_for_the_content(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    carol = sign_up_user(api_client, "carol")
    document_id = upload_document_and_get_id(api_client, alice, "private.txt", b"secret")

    response = get_with(api_client, carol, f"{DOCUMENTS_PATH}/{document_id}/content")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


# --- DELETE /documents/{id} ---


def test_the_owner_deletes_a_document_and_it_is_gone_for_everyone(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")
    post_share(api_client, alice, document_id, "bob")
    path = f"{DOCUMENTS_PATH}/{document_id}"

    response = delete_with(api_client, alice, path)

    assert response.status_code == 204
    assert response.get_data() == b""
    assert get_with(api_client, alice, path).status_code == 404
    assert get_with(api_client, bob, path).status_code == 404
    assert get_with(api_client, bob, f"{path}/content").status_code == 404
    assert get_with(api_client, bob, DOCUMENTS_PATH).get_json()["shared_documents"] == []


def test_a_collaborator_deleting_the_document_gets_403_not_allowed(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")
    bob = sign_up_user(api_client, "bob")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")
    post_share(api_client, alice, document_id, "bob")
    path = f"{DOCUMENTS_PATH}/{document_id}"

    response = delete_with(api_client, bob, path)

    assert response.status_code == 403
    assert response.get_json()["error"]["code"] == "not_allowed"
    assert get_with(api_client, alice, path).status_code == 200


def test_a_user_without_access_deleting_the_document_gets_404(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")
    carol = sign_up_user(api_client, "carol")
    document_id = upload_document_and_get_id(api_client, alice, "notes.txt", b"text")
    path = f"{DOCUMENTS_PATH}/{document_id}"

    response = delete_with(api_client, carol, path)

    assert response.status_code == 404
    assert get_with(api_client, alice, path).status_code == 200


def test_deleting_a_document_that_does_not_exist_gets_404(api_client: FlaskClient) -> None:
    alice = sign_up_user(api_client, "alice")

    response = delete_with(api_client, alice, f"{DOCUMENTS_PATH}/{NOT_AN_EXISTING_DOCUMENT_ID}")

    assert response.status_code == 404
    assert response.get_json()["error"]["code"] == "document_not_found"


# --- paths that match no endpoint ---


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/documents/abc"),
        ("GET", "/api/v1/documents/1.5"),
        ("GET", "/api/v1/documents/-1"),
        ("GET", "/api/v1/documents/abc/content"),
        ("DELETE", "/api/v1/documents/abc"),
        ("GET", "/api/v1/documents/abc/shares"),
        ("DELETE", "/api/v1/documents/1/shares/abc"),
        ("GET", "/api/v1/no-such-endpoint"),
    ],
)
def test_a_path_that_matches_no_endpoint_gets_a_json_404(
    api_client: FlaskClient, method: str, path: str
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = api_client.open(path, method=method, headers=alice.authorization_headers)

    assert response.status_code == 404
    assert response.content_type == "application/json"
    error = response.get_json()["error"]
    assert error["code"] == "not_found"
    assert error["message"]
    assert error["details"] == {}


def test_a_method_the_endpoint_does_not_accept_gets_a_json_405_listing_the_allowed_ones(
    api_client: FlaskClient,
) -> None:
    alice = sign_up_user(api_client, "alice")

    response = api_client.patch(DOCUMENTS_PATH, headers=alice.authorization_headers)

    assert response.status_code == 405
    assert response.content_type == "application/json"
    assert response.get_json()["error"]["code"] == "method_not_allowed"
    assert set(response.headers["Allow"].split(", ")) == {"GET", "POST", "HEAD", "OPTIONS"}
