"""Helpers that send comment requests, so API tests state only what they check."""

from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from tests.rest_api.document_requests import DOCUMENTS_PATH, SignedUpUser


def comments_path(document_id: int) -> str:
    return f"{DOCUMENTS_PATH}/{document_id}/comments"


def comment_path(document_id: int, comment_id: int) -> str:
    return f"{comments_path(document_id)}/{comment_id}"


def post_comment(
    client: FlaskClient,
    user: SignedUpUser,
    document_id: int,
    start_offset: int,
    end_offset: int,
    selected_text: str,
    body: str,
) -> TestResponse:
    return client.post(
        comments_path(document_id),
        json={
            "start_offset": start_offset,
            "end_offset": end_offset,
            "selected_text": selected_text,
            "body": body,
        },
        headers=user.authorization_headers,
    )


def post_comment_and_get_id(
    client: FlaskClient,
    user: SignedUpUser,
    document_id: int,
    start_offset: int,
    end_offset: int,
    selected_text: str,
    body: str,
) -> int:
    response = post_comment(
        client, user, document_id, start_offset, end_offset, selected_text, body
    )
    assert response.status_code == 201
    return int(response.get_json()["comment_id"])


def patch_comment(
    client: FlaskClient, user: SignedUpUser, document_id: int, comment_id: int, body: str
) -> TestResponse:
    return client.patch(
        comment_path(document_id, comment_id),
        json={"body": body},
        headers=user.authorization_headers,
    )
