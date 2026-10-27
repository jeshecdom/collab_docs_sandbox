from dataclasses import dataclass

from flask import request
from pydantic import BaseModel, ValidationError

from app.domain.exceptions import InvalidRequestBodyError


def parse_json_request_body[RequestSchema: BaseModel](schema: type[RequestSchema]) -> RequestSchema:
    """Reads the request body as `schema`, or raises InvalidRequestBodyError.

    This only checks the shape: that the body is a JSON object whose fields are present and
    of the right type. Whether the values are acceptable is decided by the services. Schemas
    should use pydantic's strict mode so that, for example, the number 5 is not turned into
    the text "5".
    """
    # The content type is not required to say JSON; some clients omit it.
    body = request.get_json(force=True, silent=True)
    if not isinstance(body, dict):
        raise InvalidRequestBodyError("The request body must be a JSON object.")
    try:
        return schema.model_validate(body)
    except ValidationError as error:
        field_names = sorted(
            {str(problem["loc"][0]) for problem in error.errors() if problem["loc"]}
        )
        raise InvalidRequestBodyError(
            "These fields are missing or have the wrong type: " + ", ".join(field_names) + ".",
            {"fields": field_names},
        ) from None


@dataclass(frozen=True)
class UploadedFile:
    filename: str
    content: bytes


def read_uploaded_file(field_name: str) -> UploadedFile:
    """Reads the file sent in the multipart field `field_name`, or raises InvalidRequestBodyError.

    Whether the file is acceptable is decided by the services. A request larger than
    MAX_CONTENT_LENGTH raises werkzeug's RequestEntityTooLarge here, which the error handler
    turns into the file_too_large response.
    """
    uploaded_file = request.files.get(field_name)
    if uploaded_file is None:
        raise InvalidRequestBodyError(
            f"The request must be multipart/form-data with a file in the field '{field_name}'.",
            {"fields": [field_name]},
        )
    return UploadedFile(filename=uploaded_file.filename or "", content=uploaded_file.read())
