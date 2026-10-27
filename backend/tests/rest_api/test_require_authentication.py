from datetime import UTC, datetime, timedelta

import jwt
import pytest
from flask import Blueprint, Flask
from flask.testing import FlaskClient

from app.rest_api.controllers.require_authentication import (
    get_authenticated_user,
    require_authentication,
)
from tests.conftest import TEST_JWT_SECRET_KEY
from tests.rest_api.auth_requests import post_signup

PROTECTED_PATH = "/api/v1/protected-for-test"


@pytest.fixture
def client_with_protected_route(flask_app: Flask) -> FlaskClient:
    """The real app plus one route that only the decorator protects, because M2 has no
    protected endpoint of its own."""
    protected_blueprint = Blueprint("protected_for_test", __name__)

    @protected_blueprint.get("/protected-for-test")
    @require_authentication
    def show_authenticated_user() -> dict[str, object]:
        user = get_authenticated_user()
        return {"user_id": user.user_id, "username": user.username}

    flask_app.register_blueprint(protected_blueprint, url_prefix="/api/v1")
    return flask_app.test_client(use_cookies=False)


def sign_token(claims: dict[str, object], secret_key: str = TEST_JWT_SECRET_KEY) -> str:
    return jwt.encode(claims, secret_key, algorithm="HS256")


def test_a_valid_access_token_reaches_the_view_with_the_current_user(
    client_with_protected_route: FlaskClient,
) -> None:
    signup_body = post_signup(client_with_protected_route, "alice", "right-password").get_json()

    response = client_with_protected_route.get(
        PROTECTED_PATH, headers={"Authorization": f"Bearer {signup_body['access_token']}"}
    )

    assert response.status_code == 200
    assert response.get_json() == {"user_id": signup_body["user"]["user_id"], "username": "alice"}


def test_the_bearer_scheme_is_matched_ignoring_letter_case(
    client_with_protected_route: FlaskClient,
) -> None:
    access_token = post_signup(client_with_protected_route, "alice", "right-password").get_json()[
        "access_token"
    ]

    response = client_with_protected_route.get(
        PROTECTED_PATH, headers={"Authorization": f"bearer {access_token}"}
    )

    assert response.status_code == 200


@pytest.mark.parametrize(
    "authorization_header",
    [None, "", "Bearer", "Bearer ", "Basic YWxpY2U6cGFzc3dvcmQ=", "just-a-token"],
)
def test_a_request_without_a_bearer_token_gets_missing_token(
    client_with_protected_route: FlaskClient, authorization_header: str | None
) -> None:
    headers = {} if authorization_header is None else {"Authorization": authorization_header}

    response = client_with_protected_route.get(PROTECTED_PATH, headers=headers)

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "missing_token"


@pytest.mark.parametrize("malformed_token", ["garbage", "a.b.c"])
def test_a_malformed_token_gets_invalid_token(
    client_with_protected_route: FlaskClient, malformed_token: str
) -> None:
    response = client_with_protected_route.get(
        PROTECTED_PATH, headers={"Authorization": f"Bearer {malformed_token}"}
    )

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"


def test_a_token_signed_with_another_key_gets_invalid_token(
    client_with_protected_route: FlaskClient,
) -> None:
    far_future = int((datetime.now(UTC) + timedelta(days=1)).timestamp())
    forged_token = sign_token(
        {"sub": "1", "username": "alice", "iat": 1_800_000_000, "exp": far_future},
        secret_key="a-different-secret-key-of-at-least-32-bytes",
    )

    response = client_with_protected_route.get(
        PROTECTED_PATH, headers={"Authorization": f"Bearer {forged_token}"}
    )

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_token"


def test_an_expired_token_gets_token_expired(client_with_protected_route: FlaskClient) -> None:
    expired_token = sign_token(
        {"sub": "1", "username": "alice", "iat": 1_000_000_000, "exp": 1_000_000_900}
    )

    response = client_with_protected_route.get(
        PROTECTED_PATH, headers={"Authorization": f"Bearer {expired_token}"}
    )

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "token_expired"


def test_a_refresh_token_is_not_accepted_as_an_access_token(
    client_with_protected_route: FlaskClient,
) -> None:
    response = post_signup(client_with_protected_route, "alice", "right-password")
    refresh_cookie = response.headers.get("Set-Cookie", "")
    refresh_token = refresh_cookie.split(";")[0].split("=", 1)[1]

    guarded_response = client_with_protected_route.get(
        PROTECTED_PATH, headers={"Authorization": f"Bearer {refresh_token}"}
    )

    assert guarded_response.status_code == 401
    assert guarded_response.get_json()["error"]["code"] == "invalid_token"


def test_the_health_endpoint_needs_no_token(client_with_protected_route: FlaskClient) -> None:
    assert client_with_protected_route.get("/api/v1/health").status_code == 200


def test_reading_the_current_user_in_an_undecorated_view_is_a_programming_error(
    flask_app: Flask,
) -> None:
    with flask_app.test_request_context(), pytest.raises(RuntimeError):
        get_authenticated_user()
