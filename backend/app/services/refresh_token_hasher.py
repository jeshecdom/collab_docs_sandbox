from abc import ABC, abstractmethod


class RefreshTokenHasher(ABC):
    """Turns a refresh token into the only form of it that is stored.

    Unlike passwords, the hash must be deterministic, because the server finds the stored row
    by hashing the token a client presents.
    """

    @abstractmethod
    def hash_refresh_token(self, refresh_token: str) -> str: ...
