from http import HTTPStatus

from flask import Blueprint, Response, jsonify, make_response, request

from app.domain.authentication_session import AuthenticationSession
from app.rest_api.controllers.application_container_access import get_application_container
from app.rest_api.controllers.refresh_token_cookie import RefreshTokenCookie
from app.rest_api.controllers.validation.auth_schemas import CredentialsRequest, LoginResponse
from app.rest_api.controllers.validation.request_parsing import parse_json_request_body

auth_blueprint = Blueprint("auth", __name__)


@auth_blueprint.post("/signup")
def sign_up() -> Response:
    credentials = parse_json_request_body(CredentialsRequest)
    session = get_application_container().auth_service.sign_up(
        credentials.username, credentials.password
    )
    return _respond_with_session(session, HTTPStatus.CREATED)


@auth_blueprint.post("/login")
def log_in() -> Response:
    credentials = parse_json_request_body(CredentialsRequest)
    session = get_application_container().auth_service.log_in(
        credentials.username, credentials.password
    )
    return _respond_with_session(session, HTTPStatus.OK)


@auth_blueprint.post("/refresh")
def refresh_session() -> Response:
    container = get_application_container()
    presented_token = RefreshTokenCookie(container.settings).read_from(request)
    session = container.auth_service.refresh_session(presented_token)
    return _respond_with_session(session, HTTPStatus.OK)


@auth_blueprint.post("/logout")
def log_out() -> Response:
    container = get_application_container()
    refresh_token_cookie = RefreshTokenCookie(container.settings)
    container.auth_service.log_out(refresh_token_cookie.read_from(request))
    response = make_response("", HTTPStatus.NO_CONTENT)
    refresh_token_cookie.clear_on(response)
    return response


def _respond_with_session(session: AuthenticationSession, status: HTTPStatus) -> Response:
    response = jsonify(LoginResponse.from_session(session).model_dump())
    response.status_code = status
    RefreshTokenCookie(get_application_container().settings).set_on(response, session.refresh_token)
    return response
