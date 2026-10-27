"""Helpers that send document and sharing requests, so API tests state only what they check."""

import io
from dataclasses import dataclass

from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from tests.rest_api.auth_requests import post_signup

DOCUMENTS_PATH = "/api/v1/documents"


@dataclass(frozen=True)
class SignedUpUser:
    user_id: int
    username: str
    authorization_headers: dict[str, str]


def sign_up_user(client: FlaskClient, username: str) -> SignedUpUser:
    response = post_signup(client, username, "right-password")
    assert response.status_code == 201
    body = response.get_json()
    return SignedUpUser(
        user_id=body["user"]["user_id"],
        username=body["user"]["username"],
        authorization_headers={"Authorization": f"Bearer {body['access_token']}"},
    )


def upload_document(
    client: FlaskClient, user: SignedUpUser, filename: str, content: bytes
) -> TestResponse:
    return client.post(
        DOCUMENTS_PATH,
        data={"file": (io.BytesIO(content), filename)},
        content_type="multipart/form-data",
        headers=user.authorization_headers,
    )


def upload_document_and_get_id(
    client: FlaskClient, user: SignedUpUser, filename: str, content: bytes
) -> int:
    response = upload_document(client, user, filename, content)
    assert response.status_code == 201
    return int(response.get_json()["document_id"])


def get_with(client: FlaskClient, user: SignedUpUser, path: str) -> TestResponse:
    return client.get(path, headers=user.authorization_headers)


def delete_with(client: FlaskClient, user: SignedUpUser, path: str) -> TestResponse:
    return client.delete(path, headers=user.authorization_headers)


def post_share(
    client: FlaskClient, user: SignedUpUser, document_id: int, username: str
) -> TestResponse:
    return client.post(
        f"{DOCUMENTS_PATH}/{document_id}/shares",
        json={"username": username},
        headers=user.authorization_headers,
    )
