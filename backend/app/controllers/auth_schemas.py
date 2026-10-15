from pydantic import BaseModel, ConfigDict

from app.domain.authentication_session import AuthenticationSession


class CredentialsRequest(BaseModel):
    """Body of signup and login. Both fields are required text; which values are acceptable,
    including empty text, is decided by the services."""

    model_config = ConfigDict(strict=True)

    username: str
    password: str


class UserSummaryResponse(BaseModel):
    user_id: int
    username: str


class LoginResponse(BaseModel):
    access_token: str
    user: UserSummaryResponse

    @classmethod
    def from_session(cls, session: AuthenticationSession) -> "LoginResponse":
        return cls(
            access_token=session.access_token,
            user=UserSummaryResponse(user_id=session.user.user_id, username=session.user.username),
        )
