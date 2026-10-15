from collections.abc import Callable
from functools import wraps

from flask import g, request

from app.controllers.application_container_access import get_application_container
from app.domain.authenticated_user import AuthenticatedUser
from app.domain.exceptions import MissingTokenError

_AUTHENTICATED_USER_ATTRIBUTE = "authenticated_user"
_BEARER_SCHEME = "bearer"


def require_authentication[**ViewArguments, ViewResult](
    view: Callable[ViewArguments, ViewResult],
) -> Callable[ViewArguments, ViewResult]:
    """Rejects the request unless it carries a valid access token.

    Apply it to every view except the auth and health endpoints. The view then reads the
    caller with `get_authenticated_user()`.
    """

    @wraps(view)
    def view_requiring_authentication(
        *args: ViewArguments.args, **kwargs: ViewArguments.kwargs
    ) -> ViewResult:
        access_token = _read_bearer_token_from_request()
        auth_service = get_application_container().auth_service
        setattr(
            g, _AUTHENTICATED_USER_ATTRIBUTE, auth_service.authenticate_access_token(access_token)
        )
        return view(*args, **kwargs)

    return view_requiring_authentication


def get_authenticated_user() -> AuthenticatedUser:
    authenticated_user: AuthenticatedUser | None = getattr(g, _AUTHENTICATED_USER_ATTRIBUTE, None)
    if authenticated_user is None:
        raise RuntimeError("This view must be decorated with @require_authentication.")
    return authenticated_user


def _read_bearer_token_from_request() -> str:
    scheme, _, credentials = request.headers.get("Authorization", "").partition(" ")
    access_token = credentials.strip()
    if scheme.lower() != _BEARER_SCHEME or not access_token:
        raise MissingTokenError("Send the access token as 'Authorization: Bearer <token>'.")
    return access_token
