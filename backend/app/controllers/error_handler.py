from http import HTTPStatus

from flask import Flask, jsonify
from flask.typing import ResponseReturnValue
from werkzeug.exceptions import HTTPException, MethodNotAllowed, RequestEntityTooLarge

from app.domain.exceptions import (
    ConflictError,
    DomainError,
    FileTooLargeError,
    InvalidInputError,
    NotAuthenticatedError,
    NotFoundError,
    PermissionDeniedError,
)

# A new error only needs to extend the right category to get its status.
_STATUS_BY_ERROR_CATEGORY: dict[type[DomainError], HTTPStatus] = {
    InvalidInputError: HTTPStatus.BAD_REQUEST,
    NotAuthenticatedError: HTTPStatus.UNAUTHORIZED,
    PermissionDeniedError: HTTPStatus.FORBIDDEN,
    NotFoundError: HTTPStatus.NOT_FOUND,
    ConflictError: HTTPStatus.CONFLICT,
    FileTooLargeError: HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
}


def register_error_handlers(flask_app: Flask) -> None:
    flask_app.register_error_handler(DomainError, _respond_to_domain_error)
    flask_app.register_error_handler(HTTPException, _respond_to_http_exception)

    def respond_to_request_body_over_limit(_error: RequestEntityTooLarge) -> ResponseReturnValue:
        # Flask rejects the body itself, before any service runs, so the domain error is built
        # here to give the response the same format as every other error.
        maximum_bytes = flask_app.config["MAX_CONTENT_LENGTH"]
        return _respond_to_domain_error(
            FileTooLargeError(
                f"The request is larger than the maximum of {maximum_bytes} bytes.",
                {"max_bytes": maximum_bytes},
            )
        )

    flask_app.register_error_handler(RequestEntityTooLarge, respond_to_request_body_over_limit)


def _respond_to_http_exception(error: HTTPException) -> ResponseReturnValue:
    """Gives the errors raised by the web framework itself, such as a path that matches no
    endpoint (including an id that is not a number) or a method an endpoint does not accept,
    the same JSON format as every other error instead of an HTML page."""
    code = error.name.lower().replace(" ", "_")
    response = jsonify(_build_error_body(code, error.description or error.name, {}))
    response.status_code = error.code or HTTPStatus.INTERNAL_SERVER_ERROR
    if isinstance(error, MethodNotAllowed) and error.valid_methods:
        response.headers["Allow"] = ", ".join(error.valid_methods)
    return response


def _respond_to_domain_error(error: DomainError) -> ResponseReturnValue:
    body = _build_error_body(error.error_code, error.message, error.details)
    return jsonify(body), _status_for(error)


def _build_error_body(code: str, message: str, details: dict[str, object]) -> dict[str, object]:
    return {"error": {"code": code, "message": message, "details": details}}


def _status_for(error: DomainError) -> HTTPStatus:
    for error_category, status in _STATUS_BY_ERROR_CATEGORY.items():
        if isinstance(error, error_category):
            return status
    return HTTPStatus.INTERNAL_SERVER_ERROR
