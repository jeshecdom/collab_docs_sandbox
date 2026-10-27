from http import HTTPStatus

from flask import Blueprint, Response, jsonify, make_response

from app.rest_api.controllers.application_container_access import get_application_container
from app.rest_api.controllers.require_authentication import (
    get_authenticated_user,
    require_authentication,
)
from app.rest_api.controllers.validation.document_schemas import (
    DocumentShareResponse,
    DocumentSharesResponse,
    ShareDocumentRequest,
)
from app.rest_api.controllers.validation.request_parsing import parse_json_request_body

document_shares_blueprint = Blueprint("document_shares", __name__)


@document_shares_blueprint.get("/<int:document_id>/shares")
@require_authentication
def list_shares(document_id: int) -> Response:
    shares = get_application_container().document_sharing_service.list_shares_of_document(
        get_authenticated_user(), document_id
    )
    body = DocumentSharesResponse(
        shares=[DocumentShareResponse.from_document_share(share) for share in shares]
    )
    return jsonify(body.model_dump())


@document_shares_blueprint.post("/<int:document_id>/shares")
@require_authentication
def share_document(document_id: int) -> Response:
    request_body = parse_json_request_body(ShareDocumentRequest)
    share = get_application_container().document_sharing_service.share_document_with_user(
        get_authenticated_user(), document_id, request_body.username
    )
    response = jsonify(DocumentShareResponse.from_document_share(share).model_dump())
    response.status_code = HTTPStatus.CREATED
    return response


@document_shares_blueprint.delete("/<int:document_id>/shares/<int:user_id>")
@require_authentication
def revoke_share(document_id: int, user_id: int) -> Response:
    get_application_container().document_sharing_service.revoke_access_of_user(
        get_authenticated_user(), document_id, user_id
    )
    return make_response("", HTTPStatus.NO_CONTENT)
