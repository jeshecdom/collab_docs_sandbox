from app.services.password_hasher import PasswordHasher

HASH_PREFIX = "fake-hash-of:"


class FakePasswordHasher(PasswordHasher):
    """Readable, instant and deterministic. Records verifications so tests can see them."""

    def __init__(self) -> None:
        self.verified_passwords: list[str] = []

    def hash_password(self, password: str) -> str:
        return HASH_PREFIX + password

    def verify_password(self, password: str, password_hash: str) -> bool:
        self.verified_passwords.append(password)
        return password_hash == HASH_PREFIX + password
