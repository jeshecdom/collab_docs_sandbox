from datetime import timedelta

import jwt

from app.domain.authenticated_user import AuthenticatedUser
from app.domain.exceptions import InvalidTokenError, TokenExpiredError
from app.services.access_token_issuer import AccessTokenIssuer
from app.services.clock import Clock

_SIGNING_ALGORITHM = "HS256"
_REQUIRED_CLAIMS = ["sub", "username", "iat", "exp"]


class JwtAccessTokenIssuer(AccessTokenIssuer):
    def __init__(self, secret_key: str, token_lifetime: timedelta, clock: Clock) -> None:
        self._secret_key = secret_key
        self._token_lifetime = token_lifetime
        self._clock = clock

    def issue_access_token(self, user: AuthenticatedUser) -> str:
        issued_at = self._clock.now()
        claims = {
            "sub": str(user.user_id),
            "username": user.username,
            "iat": int(issued_at.timestamp()),
            "exp": int((issued_at + self._token_lifetime).timestamp()),
        }
        return jwt.encode(claims, self._secret_key, algorithm=_SIGNING_ALGORITHM)

    def verify_access_token(self, access_token: str) -> AuthenticatedUser:
        try:
            claims = jwt.decode(
                access_token,
                self._secret_key,
                algorithms=[_SIGNING_ALGORITHM],
                # Time claims are checked below against the injected Clock; the library would
                # use the real time, which makes expiry untestable and disagrees with `iat`
                # values issued by a fake clock.
                options={"require": _REQUIRED_CLAIMS, "verify_exp": False, "verify_iat": False},
            )
            user = AuthenticatedUser(user_id=int(claims["sub"]), username=str(claims["username"]))
            expires_at = int(claims["exp"])
        except (jwt.InvalidTokenError, ValueError, TypeError):
            raise InvalidTokenError("The access token is not valid.") from None

        if self._clock.now().timestamp() >= expires_at:
            raise TokenExpiredError("The access token has expired.")
        return user
