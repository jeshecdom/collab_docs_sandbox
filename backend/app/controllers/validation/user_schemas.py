from pydantic import BaseModel

from app.domain.user_summary import UserSummary


class UserSummaryResponse(BaseModel):
    user_id: int
    username: str

    @classmethod
    def from_user_summary(cls, user: UserSummary) -> "UserSummaryResponse":
        return cls(user_id=user.user_id, username=user.username)
