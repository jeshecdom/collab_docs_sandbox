"""Every document endpoint rejects a request without a valid access token, whatever the
document id, so the guard cannot be forgotten on a new endpoint without a test failing."""

import pytest
from flask.testing import FlaskClient

from tests.api.test_require_authentication import sign_token

DOCUMENT_PATH = "/api/v1/documents/1"

ENDPOINTS = [
    ("GET", "/api/v1/documents"),
    ("POST", "/api/v1/documents"),
    ("GET", DOCUMENT_PATH),
    ("GET", f"{DOCUMENT_PATH}/content"),
    ("DELETE", DOCUMENT_PATH),
    ("GET", f"{DOCUMENT_PATH}/shares"),
    ("POST", f"{DOCUMENT_PATH}/shares"),
    ("DELETE", f"{DOCUMENT_PATH}/shares/2"),
    ("GET", f"{DOCUMENT_PATH}/comments"),
    ("POST", f"{DOCUMENT_PATH}/comments"),
    ("PATCH", f"{DOCUMENT_PATH}/comments/3"),
    ("DELETE", f"{DOCUMENT_PATH}/comments/3"),
    ("GET", f"{DOCUMENT_PATH}/events"),
]


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_a_request_without_a_token_gets_401_missing_token(
    api_client: FlaskClient, method: str, path: str
) -> None:
    response = api_client.open(path, method=method)

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "missing_token"


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_a_request_with_an_invalid_token_gets_401_invalid_token(
    api_client: FlaskClient, method: str, path: str
) -> None:
    response = api_client.open(path, method=method, headers={"Authorization": "Bearer garbage"})

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"


@pytest.mark.parametrize(("method", "path"), ENDPOINTS)
def test_a_request_with_an_expired_token_gets_401_token_expired(
    api_client: FlaskClient, method: str, path: str
) -> None:
    expired_token = sign_token(
        {"sub": "1", "username": "alice", "iat": 1_000_000_000, "exp": 1_000_000_900}
    )

    response = api_client.open(
        path, method=method, headers={"Authorization": f"Bearer {expired_token}"}
    )

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "token_expired"
