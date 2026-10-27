from http import HTTPStatus
from typing import cast

from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ExceptionHandler

from app.domain.exceptions import DomainError
from app.http_shared.error_response_format import (
    build_error_body,
    build_error_code_from_http_phrase,
    determine_http_status_of_domain_error,
)

# Starlette looks a handler up by the class of the exception, so each one only ever receives
# the class it was registered for; its parameter is typed `Exception` to match the type the
# framework declares, and narrowed with a cast.


async def _respond_to_domain_error(_request: Request, error: Exception) -> Response:
    domain_error = cast(DomainError, error)
    return JSONResponse(
        build_error_body(domain_error.error_code, domain_error.message, domain_error.details),
        status_code=determine_http_status_of_domain_error(domain_error),
    )


async def _respond_to_http_exception(_request: Request, error: Exception) -> Response:
    """Gives the errors raised by the web framework itself, such as a path that matches no
    endpoint or a method an endpoint does not accept, the same JSON format as every other
    error instead of plain text."""
    http_exception = cast(HTTPException, error)
    phrase = HTTPStatus(http_exception.status_code).phrase
    return JSONResponse(
        build_error_body(
            build_error_code_from_http_phrase(phrase), http_exception.detail or phrase, {}
        ),
        status_code=http_exception.status_code,
        headers=http_exception.headers,
    )


ERROR_HANDLERS: dict[type[Exception], ExceptionHandler] = {
    DomainError: _respond_to_domain_error,
    HTTPException: _respond_to_http_exception,
}
