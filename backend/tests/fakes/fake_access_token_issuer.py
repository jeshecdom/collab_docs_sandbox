from app.domain.authenticated_user import AuthenticatedUser
from app.domain.exceptions import InvalidTokenError, TokenExpiredError
from app.services.access_token_issuer import AccessTokenIssuer


class FakeAccessTokenIssuer(AccessTokenIssuer):
    """Remembers what it issued; only those tokens verify, until a test expires them."""

    def __init__(self) -> None:
        self._users_by_token: dict[str, AuthenticatedUser] = {}
        self._expired_tokens: set[str] = set()

    def issue_access_token(self, user: AuthenticatedUser) -> str:
        access_token = f"access-token-{len(self._users_by_token) + 1}"
        self._users_by_token[access_token] = user
        return access_token

    def verify_access_token(self, access_token: str) -> AuthenticatedUser:
        if access_token not in self._users_by_token:
            raise InvalidTokenError("The access token is not valid.")
        if access_token in self._expired_tokens:
            raise TokenExpiredError("The access token has expired.")
        return self._users_by_token[access_token]

    def expire_token(self, access_token: str) -> None:
        self._expired_tokens.add(access_token)
