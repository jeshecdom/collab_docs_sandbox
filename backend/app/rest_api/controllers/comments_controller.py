from http import HTTPStatus

from flask import Blueprint, Response, jsonify, make_response

from app.http_shared.comment_response import CommentResponse
from app.rest_api.controllers.application_container_access import get_application_container
from app.rest_api.controllers.require_authentication import (
    get_authenticated_user,
    require_authentication,
)
from app.rest_api.controllers.validation.comment_schemas import (
    CommentsResponse,
    CreateCommentRequest,
    EditCommentRequest,
)
from app.rest_api.controllers.validation.request_parsing import parse_json_request_body

comments_blueprint = Blueprint("comments", __name__)


@comments_blueprint.get("/<int:document_id>/comments")
@require_authentication
def list_comments(document_id: int) -> Response:
    comments = get_application_container().comment_service.list_comments_of_document(
        get_authenticated_user(), document_id
    )
    body = CommentsResponse(
        comments=[CommentResponse.from_comment_view(comment) for comment in comments]
    )
    return jsonify(body.model_dump())


@comments_blueprint.post("/<int:document_id>/comments")
@require_authentication
def create_comment(document_id: int) -> Response:
    request_body = parse_json_request_body(CreateCommentRequest)
    comment = get_application_container().comment_service.create_comment(
        get_authenticated_user(),
        document_id,
        request_body.start_offset,
        request_body.end_offset,
        request_body.selected_text,
        request_body.body,
    )
    response = jsonify(CommentResponse.from_comment_view(comment).model_dump())
    response.status_code = HTTPStatus.CREATED
    return response


@comments_blueprint.patch("/<int:document_id>/comments/<int:comment_id>")
@require_authentication
def edit_comment(document_id: int, comment_id: int) -> Response:
    request_body = parse_json_request_body(EditCommentRequest)
    comment = get_application_container().comment_service.edit_comment(
        get_authenticated_user(), document_id, comment_id, request_body.body
    )
    return jsonify(CommentResponse.from_comment_view(comment).model_dump())


@comments_blueprint.delete("/<int:document_id>/comments/<int:comment_id>")
@require_authentication
def delete_comment(document_id: int, comment_id: int) -> Response:
    get_application_container().comment_service.delete_comment(
        get_authenticated_user(), document_id, comment_id
    )
    return make_response("", HTTPStatus.NO_CONTENT)
