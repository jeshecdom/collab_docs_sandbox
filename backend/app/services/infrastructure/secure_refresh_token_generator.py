import secrets

from app.services.refresh_token_generator import RefreshTokenGenerator

# Spec section 13: 32 random bytes from a cryptographically secure generator.
_REFRESH_TOKEN_RANDOM_BYTES = 32


class SecureRefreshTokenGenerator(RefreshTokenGenerator):
    def generate_refresh_token(self) -> str:
        return secrets.token_urlsafe(_REFRESH_TOKEN_RANDOM_BYTES)
