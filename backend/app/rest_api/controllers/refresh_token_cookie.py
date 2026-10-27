from flask import Request, Response

from app.http_shared.url_prefixes import AUTH_URL_PREFIX
from app.settings import Settings

_REFRESH_COOKIE_NAME = "refresh_token"
_SECONDS_PER_DAY = 24 * 60 * 60


class RefreshTokenCookie:
    """How the refresh token travels in the browser (spec section 13).

    HttpOnly keeps scripts from reading it, SameSite=Strict keeps other sites from triggering
    requests with it, and the narrow Path means it is sent only to the auth endpoints. There is
    no Domain attribute, so the cookie is never sent to other subdomains.
    """

    def __init__(self, settings: Settings) -> None:
        self._secure = settings.refresh_cookie_secure
        self._max_age_seconds = settings.refresh_token_lifetime_days * _SECONDS_PER_DAY

    def read_from(self, request: Request) -> str | None:
        return request.cookies.get(_REFRESH_COOKIE_NAME)

    def set_on(self, response: Response, refresh_token: str) -> None:
        response.set_cookie(
            _REFRESH_COOKIE_NAME,
            refresh_token,
            max_age=self._max_age_seconds,
            path=AUTH_URL_PREFIX,
            secure=self._secure,
            httponly=True,
            samesite="Strict",
        )

    def clear_on(self, response: Response) -> None:
        # Attributes must match those used to set the cookie, or the browser keeps the old one.
        response.delete_cookie(
            _REFRESH_COOKIE_NAME,
            path=AUTH_URL_PREFIX,
            secure=self._secure,
            httponly=True,
            samesite="Strict",
        )
