from abc import ABC, abstractmethod


class PasswordHasher(ABC):
    @abstractmethod
    def hash_password(self, password: str) -> str:
        """Returns a self-describing hash: it includes its own salt and parameters."""

    @abstractmethod
    def verify_password(self, password: str, password_hash: str) -> bool: ...
