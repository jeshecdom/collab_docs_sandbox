import hashlib

from app.services.refresh_token_hasher import RefreshTokenHasher


class Sha256RefreshTokenHasher(RefreshTokenHasher):
    """SHA-256 hex digest. A fast hash is safe here, unlike for passwords, because the token
    is random and high-entropy, so there is nothing to guess."""

    def hash_refresh_token(self, refresh_token: str) -> str:
        return hashlib.sha256(refresh_token.encode("utf-8")).hexdigest()
