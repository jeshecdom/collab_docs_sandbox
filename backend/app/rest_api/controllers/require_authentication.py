from collections.abc import Callable
from functools import wraps

from flask import g, request

from app.domain.authenticated_user import AuthenticatedUser
from app.http_shared.bearer_token import read_bearer_token
from app.rest_api.controllers.application_container_access import get_application_container

_AUTHENTICATED_USER_ATTRIBUTE = "authenticated_user"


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
        access_token = read_bearer_token(request.headers.get("Authorization", ""))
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
