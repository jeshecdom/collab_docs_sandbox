from argon2 import PasswordHasher as ArgonPasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.services.password_hasher import PasswordHasher


class Argon2PasswordHasher(PasswordHasher):
    def __init__(self) -> None:
        # argon2-cffi's default variant is Argon2id with the library's recommended parameters.
        self._argon_hasher = ArgonPasswordHasher()

    def hash_password(self, password: str) -> str:
        return self._argon_hasher.hash(password)

    def verify_password(self, password: str, password_hash: str) -> bool:
        try:
            return self._argon_hasher.verify(password_hash, password)
        except (VerificationError, InvalidHashError):
            return False
        except UnicodeEncodeError:
            # Text with lone surrogates cannot be encoded, so it cannot match any hash.
            return False
