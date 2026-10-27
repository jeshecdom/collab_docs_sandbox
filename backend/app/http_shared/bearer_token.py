from app.domain.exceptions import MissingTokenError

_BEARER_SCHEME = "bearer"


def read_bearer_token(authorization_header: str) -> str:
    """The access token in an `Authorization: Bearer <token>` header, shared by the REST API
    and the events service so that both reject a missing or malformed header identically."""
    scheme, _, credentials = authorization_header.partition(" ")
    access_token = credentials.strip()
    if scheme.lower() != _BEARER_SCHEME or not access_token:
        raise MissingTokenError("Send the access token as 'Authorization: Bearer <token>'.")
    return access_token
