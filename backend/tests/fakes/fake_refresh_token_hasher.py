from app.services.refresh_token_hasher import RefreshTokenHasher

HASH_PREFIX = "fake-token-hash-of:"


class FakeRefreshTokenHasher(RefreshTokenHasher):
    def hash_refresh_token(self, refresh_token: str) -> str:
        return HASH_PREFIX + refresh_token
