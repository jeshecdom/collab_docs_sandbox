"""How an error looks over HTTP (spec section 11), independent of the web framework.

The REST API (Flask) and the events service (Starlette) both answer errors with these functions,
so a client cannot tell from an error which of them produced it.
"""

from http import HTTPStatus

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


def determine_http_status_of_domain_error(error: DomainError) -> HTTPStatus:
    for error_category, status in _STATUS_BY_ERROR_CATEGORY.items():
        if isinstance(error, error_category):
            return status
    return HTTPStatus.INTERNAL_SERVER_ERROR


def build_error_body(code: str, message: str, details: dict[str, object]) -> dict[str, object]:
    return {"error": {"code": code, "message": message, "details": details}}


def build_error_code_from_http_phrase(phrase: str) -> str:
    """The code of an error the web framework raised itself, from its standard phrase:
    "Not Found" becomes `not_found` and "Method Not Allowed" becomes `method_not_allowed`."""
    return phrase.lower().replace(" ", "_")
