from abc import ABC, abstractmethod

from app.domain.authenticated_user import AuthenticatedUser


class AccessTokenIssuer(ABC):
    @abstractmethod
    def issue_access_token(self, user: AuthenticatedUser) -> str: ...

    @abstractmethod
    def verify_access_token(self, access_token: str) -> AuthenticatedUser:
        """Raises InvalidTokenError for a token that is malformed, forged or lacks a claim,
        and TokenExpiredError for a genuine token past its lifetime."""
