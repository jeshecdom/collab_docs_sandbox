from app.domain.authenticated_user import AuthenticatedUser
from app.services.access_token_issuer import AccessTokenIssuer


class AccessTokenAuthenticator:
    """Tells who sent a request from its access token, and does nothing else.

    The events service needs this and nothing from `AuthService`, whose other operations
    change data (they create and revoke refresh tokens). Verifying a token needs no database
    query (spec section 13).
    """

    def __init__(self, access_token_issuer: AccessTokenIssuer) -> None:
        self._access_token_issuer = access_token_issuer

    def authenticate_access_token(self, access_token: str) -> AuthenticatedUser:
        return self._access_token_issuer.verify_access_token(access_token)
