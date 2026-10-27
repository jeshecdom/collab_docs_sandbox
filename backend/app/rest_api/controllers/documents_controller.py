from http import HTTPStatus

from flask import Blueprint, Response, jsonify, make_response

from app.rest_api.controllers.application_container_access import get_application_container
from app.rest_api.controllers.require_authentication import (
    get_authenticated_user,
    require_authentication,
)
from app.rest_api.controllers.validation.document_schemas import (
    DocumentDetailResponse,
    DocumentListsResponse,
    DocumentSummaryResponse,
)
from app.rest_api.controllers.validation.request_parsing import read_uploaded_file

documents_blueprint = Blueprint("documents", __name__)

_UPLOAD_FIELD_NAME = "file"


@documents_blueprint.get("")
@require_authentication
def list_documents() -> Response:
    lists = get_application_container().document_service.list_documents_of_user(
        get_authenticated_user()
    )
    return jsonify(DocumentListsResponse.from_document_lists(lists).model_dump())


@documents_blueprint.post("")
@require_authentication
def upload_document() -> Response:
    uploaded_file = read_uploaded_file(_UPLOAD_FIELD_NAME)
    summary = get_application_container().document_service.upload_document(
        get_authenticated_user(), uploaded_file.filename, uploaded_file.content
    )
    response = jsonify(DocumentSummaryResponse.from_document_summary(summary).model_dump())
    response.status_code = HTTPStatus.CREATED
    return response


@documents_blueprint.get("/<int:document_id>")
@require_authentication
def show_document(document_id: int) -> Response:
    detail = get_application_container().document_service.get_document_detail(
        get_authenticated_user(), document_id
    )
    return jsonify(DocumentDetailResponse.from_document_detail(detail).model_dump())


@documents_blueprint.get("/<int:document_id>/content")
@require_authentication
def show_document_content(document_id: int) -> Response:
    content = get_application_container().document_service.get_document_content(
        get_authenticated_user(), document_id
    )
    # Flask adds "; charset=utf-8" to text types.
    return Response(content, mimetype="text/plain")


@documents_blueprint.delete("/<int:document_id>")
@require_authentication
def delete_document(document_id: int) -> Response:
    get_application_container().document_service.delete_document(
        get_authenticated_user(), document_id
    )
    return make_response("", HTTPStatus.NO_CONTENT)
