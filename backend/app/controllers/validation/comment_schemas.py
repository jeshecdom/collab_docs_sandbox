from pydantic import BaseModel, ConfigDict

from app.controllers.validation.timestamp_format import ApiTimestamp
from app.controllers.validation.user_schemas import UserSummaryResponse
from app.domain.comment_author import CommentAuthor
from app.domain.comment_view import CommentView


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


class CommentAuthorResponse(BaseModel):
    user_id: int
    username: str
    participant_number: int

    @classmethod
    def from_comment_author(cls, author: CommentAuthor) -> "CommentAuthorResponse":
        return cls(
            user_id=author.user_id,
            username=author.username,
            participant_number=author.participant_number,
        )


class CommentResponse(BaseModel):
    comment_id: int
    document_id: int
    author: CommentAuthorResponse
    start_offset: int
    end_offset: int
    selected_text: str
    body: str
    created_at: ApiTimestamp
    last_edited_at: ApiTimestamp | None
    last_edited_by: UserSummaryResponse | None

    @classmethod
    def from_comment_view(cls, comment: CommentView) -> "CommentResponse":
        return cls(
            comment_id=comment.comment_id,
            document_id=comment.document_id,
            author=CommentAuthorResponse.from_comment_author(comment.author),
            start_offset=comment.start_offset,
            end_offset=comment.end_offset,
            selected_text=comment.selected_text,
            body=comment.body,
            created_at=comment.created_at,
            last_edited_at=comment.last_edited_at,
            last_edited_by=(
                None
                if comment.last_edited_by is None
                else UserSummaryResponse.from_user_summary(comment.last_edited_by)
            ),
        )


class CommentsResponse(BaseModel):
    comments: list[CommentResponse]
