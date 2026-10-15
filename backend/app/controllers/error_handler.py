from http import HTTPStatus

from flask import Flask, jsonify
from flask.typing import ResponseReturnValue

from app.domain.exceptions import (
    ConflictError,
    DomainError,
    InvalidInputError,
    NotAuthenticatedError,
)

# A new error only needs to extend the right category to get its status. Later milestones add
# the remaining categories (not allowed, not found) here.
_STATUS_BY_ERROR_CATEGORY: dict[type[DomainError], HTTPStatus] = {
    InvalidInputError: HTTPStatus.BAD_REQUEST,
    NotAuthenticatedError: HTTPStatus.UNAUTHORIZED,
    ConflictError: HTTPStatus.CONFLICT,
}


def register_error_handlers(flask_app: Flask) -> None:
    flask_app.register_error_handler(DomainError, _respond_to_domain_error)


def _respond_to_domain_error(error: DomainError) -> ResponseReturnValue:
    body = {"error": {"code": error.error_code, "message": error.message, "details": error.details}}
    return jsonify(body), _status_for(error)


def _status_for(error: DomainError) -> HTTPStatus:
    for error_category, status in _STATUS_BY_ERROR_CATEGORY.items():
        if isinstance(error, error_category):
            return status
    return HTTPStatus.INTERNAL_SERVER_ERROR
