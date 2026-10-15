from app.services.refresh_token_generator import RefreshTokenGenerator


class FakeRefreshTokenGenerator(RefreshTokenGenerator):
    """Hands out the tokens a test lists, in order, so the test knows what will be stored."""

    def __init__(self, tokens_to_generate: list[str]) -> None:
        self._remaining_tokens = list(tokens_to_generate)

    def generate_refresh_token(self) -> str:
        return self._remaining_tokens.pop(0)
