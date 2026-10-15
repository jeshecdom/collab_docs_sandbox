from abc import ABC, abstractmethod


class RefreshTokenGenerator(ABC):
    @abstractmethod
    def generate_refresh_token(self) -> str:
        """Returns a new, unguessable token, safe to place in a cookie."""
