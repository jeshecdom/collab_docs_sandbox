"""Helpers that send auth requests and read the refresh cookie, for tests that use a client
without a cookie jar so that every cookie sent is visible in the test."""

from http.cookies import Morsel, SimpleCookie

from flask.testing import FlaskClient
from werkzeug.test import TestResponse

REFRESH_COOKIE_NAME = "refresh_token"
AUTH_PATH = "/api/v1/auth"


def post_signup(client: FlaskClient, username: str, password: str) -> TestResponse:
    return client.post(f"{AUTH_PATH}/signup", json={"username": username, "password": password})


def post_login(client: FlaskClient, username: str, password: str) -> TestResponse:
    return client.post(f"{AUTH_PATH}/login", json={"username": username, "password": password})


def post_refresh(client: FlaskClient, refresh_token: str | None) -> TestResponse:
    return client.post(f"{AUTH_PATH}/refresh", headers=_cookie_header(refresh_token))


def post_logout(client: FlaskClient, refresh_token: str | None) -> TestResponse:
    return client.post(f"{AUTH_PATH}/logout", headers=_cookie_header(refresh_token))


def read_refresh_cookie(response: TestResponse) -> Morsel[str]:
    cookie: SimpleCookie = SimpleCookie()
    for set_cookie_header in response.headers.getlist("Set-Cookie"):
        cookie.load(set_cookie_header)
    return cookie[REFRESH_COOKIE_NAME]


def _cookie_header(refresh_token: str | None) -> dict[str, str]:
    if refresh_token is None:
        return {}
    return {"Cookie": f"{REFRESH_COOKIE_NAME}={refresh_token}"}
