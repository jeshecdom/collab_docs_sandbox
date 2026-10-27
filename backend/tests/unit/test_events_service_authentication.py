"""The events service's counterpart of `test_require_authentication.py`: the decorator that
protects its endpoints, tried on a minimal Starlette app with one protected route."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import jwt
import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from app.domain.authenticated_user import AuthenticatedUser
from app.events_service.error_handlers import ERROR_HANDLERS
from app.events_service.require_authentication import (
    get_authenticated_user,
    require_authentication,
)
from app.services.access_token_authenticator import AccessTokenAuthenticator
from app.services.infrastructure.jwt_access_token_issuer import JwtAccessTokenIssuer
from tests.conftest import TEST_JWT_SECRET_KEY
from tests.fakes.fake_clock import FakeClock

pytestmark = pytest.mark.anyio

NOON = datetime(2026, 10, 5, 12, 0, tzinfo=UTC)
TOKEN_LIFETIME = timedelta(minutes=15)


@require_authentication
async def show_authenticated_user(request: Request) -> Response:
    user = get_authenticated_user(request)
    return JSONResponse({"user_id": user.user_id, "username": user.username})


@pytest.fixture
def token_issuer() -> JwtAccessTokenIssuer:
    return JwtAccessTokenIssuer(TEST_JWT_SECRET_KEY, TOKEN_LIFETIME, FakeClock(NOON))


@pytest.fixture
async def client(token_issuer: JwtAccessTokenIssuer) -> AsyncIterator[httpx.AsyncClient]:
    application = Starlette(
        routes=[Route("/protected-for-test", show_authenticated_user)],
        exception_handlers=ERROR_HANDLERS,
    )
    application.state.container = SimpleNamespace(
        access_token_authenticator=AccessTokenAuthenticator(token_issuer)
    )
    # These responses are complete, so the in-process transport is enough here, unlike for the
    # endless event streams (see tests/events_service/running_service.py).
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="http://test"
    ) as test_client:
        yield test_client


async def test_a_valid_access_token_reaches_the_endpoint_with_the_current_user(
    client: httpx.AsyncClient, token_issuer: JwtAccessTokenIssuer
) -> None:
    token = token_issuer.issue_access_token(AuthenticatedUser(user_id=42, username="alice"))

    response = await client.get("/protected-for-test", headers={"Authorization": f"Bearer {token}"})

    assert response.status_code == 200
    assert response.json() == {"user_id": 42, "username": "alice"}


async def test_a_request_without_a_bearer_token_gets_missing_token(
    client: httpx.AsyncClient,
) -> None:
    response = await client.get("/protected-for-test")

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "missing_token"


async def test_a_malformed_token_gets_invalid_token(client: httpx.AsyncClient) -> None:
    response = await client.get("/protected-for-test", headers={"Authorization": "Bearer garbage"})

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


async def test_a_token_signed_with_another_key_gets_invalid_token(
    client: httpx.AsyncClient,
) -> None:
    forged_token = jwt.encode(
        {"sub": "1", "username": "alice", "iat": 1, "exp": 4_000_000_000},
        "another-secret-key-of-at-least-32-bytes",
        algorithm="HS256",
    )

    response = await client.get(
        "/protected-for-test", headers={"Authorization": f"Bearer {forged_token}"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_token"


async def test_an_expired_token_gets_token_expired(client: httpx.AsyncClient) -> None:
    expired_token = JwtAccessTokenIssuer(
        TEST_JWT_SECRET_KEY, TOKEN_LIFETIME, FakeClock(NOON - timedelta(days=1))
    ).issue_access_token(AuthenticatedUser(user_id=42, username="alice"))

    response = await client.get(
        "/protected-for-test", headers={"Authorization": f"Bearer {expired_token}"}
    )

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "token_expired"


def test_reading_the_current_user_in_an_undecorated_endpoint_is_a_programming_error() -> None:
    with pytest.raises(RuntimeError, match="require_authentication"):
        get_authenticated_user(Request({"type": "http"}))
