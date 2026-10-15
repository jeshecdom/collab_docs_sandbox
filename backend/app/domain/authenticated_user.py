from dataclasses import dataclass


@dataclass(frozen=True)
class AuthenticatedUser:
    """The caller's identity as proven by a valid access token.

    Built from the token's claims without a database query (spec section 13), so it holds
    only what the token carries.
    """

    user_id: int
    username: str
