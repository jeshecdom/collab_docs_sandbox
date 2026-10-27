import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import jwt
import pytest
from flask import Flask
from flask.testing import FlaskClient

from app.repositories.unit_of_work import UnitOfWorkFactory
from app.rest_api import create_app
from app.settings import Settings
from tests.conftest import TEST_JWT_SECRET_KEY
from tests.rest_api.auth_requests import (
    post_login,
    post_logout,
    post_refresh,
    post_signup,
    read_refresh_cookie,
)


@pytest.fixture
def cookieless_client(flask_app: Flask) -> FlaskClient:
    """A client with no cookie jar, so each test passes the refresh cookie explicitly."""
    return flask_app.test_client(use_cookies=False)


# --- POST /auth/signup ---


def test_signup_creates_the_account_and_logs_the_user_in(cookieless_client: FlaskClient) -> None:
    response = post_signup(cookieless_client, "alice", "long-enough-password")

    assert response.status_code == 201
    body = response.get_json()
    assert set(body) == {"access_token", "user"}
    assert body["user"]["username"] == "alice"
    assert isinstance(body["user"]["user_id"], int)
    assert read_refresh_cookie(response).value != ""


def test_signup_returns_an_access_token_with_the_claims_of_the_spec(
    cookieless_client: FlaskClient,
) -> None:
    response = post_signup(cookieless_client, "alice", "long-enough-password")

    body = response.get_json()
    claims = jwt.decode(body["access_token"], TEST_JWT_SECRET_KEY, algorithms=["HS256"])
    assert claims["sub"] == str(body["user"]["user_id"])
    assert claims["username"] == "alice"
    assert claims["exp"] - claims["iat"] == 15 * 60


def test_signup_stores_an_argon2id_hash_and_the_hash_of_the_refresh_token(
    cookieless_client: FlaskClient, unit_of_work_factory: UnitOfWorkFactory
) -> None:
    response = post_signup(cookieless_client, "alice", "long-enough-password")

    refresh_token = read_refresh_cookie(response).value
    with unit_of_work_factory.create_unit_of_work() as unit_of_work:
        stored_user = unit_of_work.users.find_user_by_username("alice")
        stored_token = unit_of_work.refresh_tokens.find_refresh_token_by_hash(
            hashlib.sha256(refresh_token.encode("utf-8")).hexdigest()
        )
    assert stored_user is not None
    assert stored_user.password_hash.startswith("$argon2id$")
    assert "long-enough-password" not in stored_user.password_hash
    assert stored_token is not None
    assert stored_token.user_id == stored_user.user_id


def test_signup_keeps_the_username_as_typed(cookieless_client: FlaskClient) -> None:
    response = post_signup(cookieless_client, "MiXeD_Case", "long-enough-password")

    assert response.get_json()["user"]["username"] == "MiXeD_Case"


@pytest.mark.parametrize(
    "rejected_username", ["", "A" * 21, "has space", "dot.ted", "ünïcode", "new\nline"]
)
def test_signup_rejects_an_invalid_username(
    cookieless_client: FlaskClient, rejected_username: str
) -> None:
    response = post_signup(cookieless_client, rejected_username, "long-enough-password")

    assert response.status_code == 400
    assert response.get_json()["error"]["code"] == "invalid_username"


@pytest.mark.parametrize("rejected_password", ["", "short", "x" * 129])
def test_signup_rejects_an_invalid_password(
    cookieless_client: FlaskClient, rejected_password: str
) -> None:
    response = post_signup(cookieless_client, "alice", rejected_password)

    assert response.status_code == 400
    error = response.get_json()["error"]
    assert error["code"] == "invalid_password"
    assert error["details"] == {"min_length": 8, "max_length": 128}


def test_signup_rejects_a_username_taken_ignoring_case(cookieless_client: FlaskClient) -> None:
    post_signup(cookieless_client, "Alice", "long-enough-password")

    response = post_signup(cookieless_client, "alice", "another-password")

    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "username_taken"


def test_a_failed_signup_sets_no_cookie(cookieless_client: FlaskClient) -> None:
    response = post_signup(cookieless_client, "", "long-enough-password")

    assert response.headers.getlist("Set-Cookie") == []


@pytest.mark.parametrize("endpoint", ["signup", "login"])
@pytest.mark.parametrize(
    "request_arguments",
    [
        {"data": "username=alice&password=right-password"},
        {"data": "{not valid json"},
        {"data": ""},
        {"json": ["alice", "right-password"]},
        {"json": "alice"},
        {"json": None},
    ],
)
def test_a_body_that_is_not_a_json_object_is_a_bad_request(
    cookieless_client: FlaskClient, endpoint: str, request_arguments: dict[str, object]
) -> None:
    response = cookieless_client.post(f"/api/v1/auth/{endpoint}", **request_arguments)

    assert response.status_code == 400
    error = response.get_json()["error"]
    assert error["code"] == "invalid_request_body"
    assert error["details"] == {}
    assert response.headers.getlist("Set-Cookie") == []


@pytest.mark.parametrize("endpoint", ["signup", "login"])
@pytest.mark.parametrize(
    "body, expected_fields",
    [
        ({}, ["password", "username"]),
        ({"username": "alice"}, ["password"]),
        ({"password": "right-password"}, ["username"]),
        ({"username": 5, "password": "right-password"}, ["username"]),
        ({"username": "alice", "password": None}, ["password"]),
        ({"username": ["alice"], "password": 12345678}, ["password", "username"]),
    ],
)
def test_a_missing_or_wrongly_typed_field_is_a_bad_request_naming_the_field(
    cookieless_client: FlaskClient,
    endpoint: str,
    body: dict[str, object],
    expected_fields: list[str],
) -> None:
    response = cookieless_client.post(f"/api/v1/auth/{endpoint}", json=body)

    assert response.status_code == 400
    error = response.get_json()["error"]
    assert error["code"] == "invalid_request_body"
    assert error["details"] == {"fields": expected_fields}


def test_empty_text_fields_are_checked_by_the_rules_of_their_values(
    cookieless_client: FlaskClient,
) -> None:
    empty_username = post_signup(cookieless_client, "", "long-enough-password")
    empty_password = post_signup(cookieless_client, "alice", "")
    both_empty = post_signup(cookieless_client, "", "")

    assert empty_username.get_json()["error"]["code"] == "invalid_username"
    assert empty_password.get_json()["error"]["code"] == "invalid_password"
    assert both_empty.get_json()["error"]["code"] == "invalid_username"


def test_extra_fields_in_the_body_are_ignored(cookieless_client: FlaskClient) -> None:
    response = cookieless_client.post(
        "/api/v1/auth/signup",
        json={"username": "alice", "password": "long-enough-password", "role": "admin"},
    )

    assert response.status_code == 201


def test_endpoints_without_a_request_body_ignore_whatever_body_arrives(
    cookieless_client: FlaskClient,
) -> None:
    refresh_token = read_refresh_cookie(
        post_signup(cookieless_client, "alice", "right-password")
    ).value
    cookie_header = {"Cookie": f"refresh_token={refresh_token}"}

    refresh_response = cookieless_client.post(
        "/api/v1/auth/refresh", data="{not valid json", headers=cookie_header
    )
    next_refresh_token = read_refresh_cookie(refresh_response).value
    logout_response = cookieless_client.post(
        "/api/v1/auth/logout",
        data="{not valid json",
        headers={"Cookie": f"refresh_token={next_refresh_token}"},
    )

    assert refresh_response.status_code == 200
    assert logout_response.status_code == 204


def test_error_responses_use_the_error_format_of_the_spec(cookieless_client: FlaskClient) -> None:
    response = post_signup(cookieless_client, "", "long-enough-password")

    body = response.get_json()
    assert list(body) == ["error"]
    assert set(body["error"]) == {"code", "message", "details"}
    assert isinstance(body["error"]["message"], str)
    assert isinstance(body["error"]["details"], dict)


# --- POST /auth/login ---


def test_login_returns_the_login_body_and_a_cookie(cookieless_client: FlaskClient) -> None:
    signup_response = post_signup(cookieless_client, "alice", "right-password")

    response = post_login(cookieless_client, "alice", "right-password")

    assert response.status_code == 200
    body = response.get_json()
    assert body["user"] == signup_response.get_json()["user"]
    assert body["access_token"] != ""
    assert read_refresh_cookie(response).value != read_refresh_cookie(signup_response).value


def test_login_ignores_letter_case_of_the_username_and_returns_it_as_stored(
    cookieless_client: FlaskClient,
) -> None:
    post_signup(cookieless_client, "Alice", "right-password")

    response = post_login(cookieless_client, "aLICE", "right-password")

    assert response.status_code == 200
    assert response.get_json()["user"]["username"] == "Alice"


def test_wrong_password_and_unknown_username_return_identical_responses(
    cookieless_client: FlaskClient,
) -> None:
    post_signup(cookieless_client, "alice", "right-password")

    wrong_password = post_login(cookieless_client, "alice", "wrong-password")
    unknown_username = post_login(cookieless_client, "nobody", "wrong-password")

    assert wrong_password.status_code == 401
    assert unknown_username.status_code == wrong_password.status_code
    assert unknown_username.get_json() == wrong_password.get_json()
    assert wrong_password.get_json()["error"]["code"] == "invalid_credentials"
    assert unknown_username.headers.getlist("Set-Cookie") == []
    assert wrong_password.headers.getlist("Set-Cookie") == []


def test_login_with_a_username_postgresql_cannot_store_is_a_plain_refusal(
    cookieless_client: FlaskClient,
) -> None:
    response = post_login(cookieless_client, "nul\x00byte", "any-password")

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_credentials"


# --- the refresh cookie (spec section 13) ---


@pytest.mark.parametrize("request_that_sets_the_cookie", ["signup", "login", "refresh"])
def test_the_refresh_cookie_has_the_attributes_of_the_spec(
    cookieless_client: FlaskClient, request_that_sets_the_cookie: str
) -> None:
    signup_response = post_signup(cookieless_client, "alice", "right-password")
    responses = {
        "signup": signup_response,
        "login": post_login(cookieless_client, "alice", "right-password"),
        "refresh": post_refresh(cookieless_client, read_refresh_cookie(signup_response).value),
    }

    cookie = read_refresh_cookie(responses[request_that_sets_the_cookie])

    assert cookie["httponly"] is True
    assert cookie["secure"] is True
    assert cookie["samesite"] == "Strict"
    assert cookie["path"] == "/api/v1/auth"
    assert cookie["max-age"] == "604800"
    assert cookie["domain"] == ""


def test_the_cookie_secure_attribute_follows_the_configuration(clean_database_url: str) -> None:
    insecure_settings = Settings.from_environment(
        {
            "DATABASE_URL": clean_database_url,
            "JWT_SECRET_KEY": TEST_JWT_SECRET_KEY,
            "REFRESH_COOKIE_SECURE": "false",
        }
    )
    client = create_app(insecure_settings).test_client(use_cookies=False)

    response = post_signup(client, "alice", "right-password")

    assert read_refresh_cookie(response)["secure"] == ""


# --- POST /auth/refresh ---


def test_refresh_returns_a_new_login_body_and_a_new_cookie(cookieless_client: FlaskClient) -> None:
    signup_response = post_signup(cookieless_client, "alice", "right-password")
    first_token = read_refresh_cookie(signup_response).value

    response = post_refresh(cookieless_client, first_token)

    assert response.status_code == 200
    body = response.get_json()
    assert body["user"] == signup_response.get_json()["user"]
    claims = jwt.decode(body["access_token"], TEST_JWT_SECRET_KEY, algorithms=["HS256"])
    assert claims["username"] == "alice"
    assert read_refresh_cookie(response).value not in ("", first_token)


def test_a_rotated_refresh_token_cannot_be_used_twice(cookieless_client: FlaskClient) -> None:
    first_token = read_refresh_cookie(
        post_signup(cookieless_client, "alice", "right-password")
    ).value
    second_token = read_refresh_cookie(post_refresh(cookieless_client, first_token)).value

    reuse_response = post_refresh(cookieless_client, first_token)
    next_response = post_refresh(cookieless_client, second_token)

    assert reuse_response.status_code == 401
    assert reuse_response.get_json()["error"]["code"] == "invalid_refresh_token"
    assert next_response.status_code == 200


def test_two_simultaneous_refreshes_with_the_same_token_let_only_one_win(
    flask_app: Flask,
) -> None:
    signup_client = flask_app.test_client(use_cookies=False)
    refresh_token = read_refresh_cookie(post_signup(signup_client, "alice", "right-password")).value
    both_requests_ready = Barrier(2)

    def refresh_once() -> int:
        # A client per thread, as each browser tab would be.
        client = flask_app.test_client(use_cookies=False)
        both_requests_ready.wait()
        return post_refresh(client, refresh_token).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        status_codes = sorted(executor.map(lambda _: refresh_once(), range(2)))

    assert status_codes == [200, 401]


@pytest.mark.parametrize("unusable_token", [None, "", "never-issued"])
def test_refresh_without_a_usable_cookie_is_refused(
    cookieless_client: FlaskClient, unusable_token: str | None
) -> None:
    response = post_refresh(cookieless_client, unusable_token)

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_refresh_token"


def test_refresh_is_refused_after_logout(cookieless_client: FlaskClient) -> None:
    refresh_token = read_refresh_cookie(
        post_signup(cookieless_client, "alice", "right-password")
    ).value
    post_logout(cookieless_client, refresh_token)

    response = post_refresh(cookieless_client, refresh_token)

    assert response.status_code == 401
    assert response.get_json()["error"]["code"] == "invalid_refresh_token"


# --- POST /auth/logout ---


def test_logout_returns_no_content_and_clears_the_cookie(cookieless_client: FlaskClient) -> None:
    refresh_token = read_refresh_cookie(
        post_signup(cookieless_client, "alice", "right-password")
    ).value

    response = post_logout(cookieless_client, refresh_token)

    assert response.status_code == 204
    assert response.data == b""
    cookie = read_refresh_cookie(response)
    assert cookie.value == ""
    assert cookie["max-age"] == "0"
    assert cookie["path"] == "/api/v1/auth"


def test_logout_revokes_only_the_presented_token(cookieless_client: FlaskClient) -> None:
    laptop_token = read_refresh_cookie(
        post_signup(cookieless_client, "alice", "right-password")
    ).value
    phone_token = read_refresh_cookie(
        post_login(cookieless_client, "alice", "right-password")
    ).value

    post_logout(cookieless_client, laptop_token)

    assert post_refresh(cookieless_client, laptop_token).status_code == 401
    assert post_refresh(cookieless_client, phone_token).status_code == 200


@pytest.mark.parametrize("unusable_token", [None, "never-issued"])
def test_logout_without_a_usable_cookie_still_succeeds_and_clears_it(
    cookieless_client: FlaskClient, unusable_token: str | None
) -> None:
    response = post_logout(cookieless_client, unusable_token)

    assert response.status_code == 204
    assert read_refresh_cookie(response).value == ""


# --- no secrets in logs ---


def test_no_password_or_token_appears_in_the_logs(
    cookieless_client: FlaskClient, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        signup_response = post_signup(cookieless_client, "alice", "my-very-secret-password")
        refresh_token = read_refresh_cookie(signup_response).value
        access_token = signup_response.get_json()["access_token"]
        post_login(cookieless_client, "alice", "my-very-secret-password")
        post_login(cookieless_client, "alice", "my-wrong-secret-password")
        post_refresh(cookieless_client, refresh_token)
        post_logout(cookieless_client, refresh_token)

    logged_text = caplog.text
    for secret in (
        "my-very-secret-password",
        "my-wrong-secret-password",
        refresh_token,
        access_token,
    ):
        assert secret not in logged_text
