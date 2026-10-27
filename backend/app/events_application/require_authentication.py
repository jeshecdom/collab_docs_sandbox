from collections.abc import Awaitable, Callable
from functools import wraps

from starlette.requests import Request
from starlette.responses import Response

from app.controllers.bearer_token import read_bearer_token
from app.domain.authenticated_user import AuthenticatedUser
from app.events_application.container_access import get_events_container

_AUTHENTICATED_USER_ATTRIBUTE = "authenticated_user"


def require_authentication(
    endpoint: Callable[[Request], Awaitable[Response]],
) -> Callable[[Request], Awaitable[Response]]:
    """Rejects the request unless it carries a valid access token.

    The counterpart of the REST API's decorator of the same name. Apply it to every endpoint
    of the events service. The endpoint then reads the caller with
    `get_authenticated_user(request)`.
    """

    @wraps(endpoint)
    async def endpoint_requiring_authentication(request: Request) -> Response:
        access_token = read_bearer_token(request.headers.get("Authorization", ""))
        # A token check is a signature check with no database query, so it is done in place
        # instead of in a worker thread.
        authenticated_user = get_events_container(
            request
        ).access_token_authenticator.authenticate_access_token(access_token)
        setattr(request.state, _AUTHENTICATED_USER_ATTRIBUTE, authenticated_user)
        return await endpoint(request)

    return endpoint_requiring_authentication


def get_authenticated_user(request: Request) -> AuthenticatedUser:
    authenticated_user: AuthenticatedUser | None = getattr(
        request.state, _AUTHENTICATED_USER_ATTRIBUTE, None
    )
    if authenticated_user is None:
        raise RuntimeError("This endpoint must be decorated with @require_authentication.")
    return authenticated_user
