from pydantic import BaseModel, ConfigDict

from app.http_shared.comment_response import CommentResponse


class CreateCommentRequest(BaseModel):
    """Body of a create request. Whether the range and the text are acceptable is decided by
    the service, which can see the document."""

    model_config = ConfigDict(strict=True)

    start_offset: int
    end_offset: int
    selected_text: str
    body: str


class EditCommentRequest(BaseModel):
    model_config = ConfigDict(strict=True)

    body: str


class CommentsResponse(BaseModel):
    comments: list[CommentResponse]
