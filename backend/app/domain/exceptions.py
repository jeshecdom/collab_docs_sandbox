"""Exceptions that cross the repository boundary."""


class DatabaseConstraintViolationError(Exception):
    """The database refused a change because it violates one of its constraints.

    Constraints are a safety net: services decide whether a change is allowed before calling
    a repository, so this normally signals a bug. The exception that remains useful to
    services is the race between two requests, for example two signups with the same username
    that both passed the service's check; `constraint_name` tells them which rule fired.

    PostgreSQL aborts the whole transaction when a statement fails, so after this exception
    the unit of work must be rolled back and not reused.
    """

    def __init__(self, message: str, constraint_name: str | None) -> None:
        super().__init__(message)
        # None when the failure has no constraint, such as a value too long for its column type.
        self.constraint_name = constraint_name


class DomainError(Exception):
    """A business rule refused the request. Carries the stable code the API exposes.

    Subclasses are grouped by the kind of refusal (invalid input, not authenticated, conflict)
    so the single error handler can choose an HTTP status per group instead of per exception.
    """

    error_code: str

    def __init__(self, message: str, details: dict[str, object] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details: dict[str, object] = details or {}


class InvalidInputError(DomainError):
    """The request is well-formed but breaks a rule on its data."""


class NotAuthenticatedError(DomainError):
    """The caller did not prove who they are, or the proof is no longer accepted."""


class ConflictError(DomainError):
    """The request conflicts with data that already exists."""


class NotFoundError(DomainError):
    """The thing asked for does not exist, or the caller may not know that it exists."""


class PermissionDeniedError(DomainError):
    """The caller can see the thing but may not perform this action on it."""

    error_code = "not_allowed"


class FileTooLargeError(DomainError):
    """The request body exceeds the upload limit."""

    error_code = "file_too_large"


class InvalidRequestBodyError(InvalidInputError):
    """The body is not the JSON object the endpoint expects: it is not JSON, not an object,
    or a field is missing or has the wrong type. Rules on the values themselves, such as the
    length of a username, are reported by their own errors."""

    error_code = "invalid_request_body"


class InvalidUsernameError(InvalidInputError):
    error_code = "invalid_username"


class InvalidPasswordError(InvalidInputError):
    error_code = "invalid_password"


class UsernameTakenError(ConflictError):
    error_code = "username_taken"


class InvalidCredentialsError(NotAuthenticatedError):
    """Deliberately covers both a wrong password and an unknown username (FR-A4)."""

    error_code = "invalid_credentials"


class InvalidRefreshTokenError(NotAuthenticatedError):
    error_code = "invalid_refresh_token"


class MissingTokenError(NotAuthenticatedError):
    error_code = "missing_token"


class InvalidTokenError(NotAuthenticatedError):
    error_code = "invalid_token"


class TokenExpiredError(NotAuthenticatedError):
    error_code = "token_expired"


class DocumentNotFoundError(NotFoundError):
    """Also raised when the document exists but the caller cannot view it, so a document's
    existence is not revealed to users without access (spec section 11)."""

    error_code = "document_not_found"


class UserNotFoundError(NotFoundError):
    """A user that rows refer to no longer exists. Users cannot be deleted in v1, so this only
    happens once a later version allows it, when a user is deleted while a request that
    involves them is running."""

    error_code = "user_not_found"


class UploadValidationError(InvalidInputError):
    """An uploaded file breaks one of the rules of FR-D2. Subclasses carry the specific code."""


class InvalidFileTypeError(UploadValidationError):
    error_code = "invalid_file_type"


class FilenameTooLongError(UploadValidationError):
    error_code = "filename_too_long"


class InvalidEncodingError(UploadValidationError):
    error_code = "invalid_encoding"


class EmptyFileError(UploadValidationError):
    error_code = "empty_file"


class TooManyLinesError(UploadValidationError):
    error_code = "too_many_lines"


class LineTooLongError(UploadValidationError):
    error_code = "line_too_long"


class UnknownUsernameError(InvalidInputError):
    error_code = "unknown_username"


class CannotShareWithOwnerError(InvalidInputError):
    error_code = "cannot_share_with_owner"


class AlreadySharedError(ConflictError):
    error_code = "already_shared"


class CommentNotFoundError(NotFoundError):
    """Also raised when the comment belongs to another document than the one in the path."""

    error_code = "comment_not_found"


class InvalidRangeError(InvalidInputError):
    """The range of a new comment is empty, starts before the text or ends after it."""

    error_code = "invalid_range"


class SelectionMismatchError(InvalidInputError):
    """The selected text the client sent differs from the document text at the given range,
    which points to a bug in the client's conversion of selections to offsets (FR-C2)."""

    error_code = "selection_mismatch"


class InvalidCommentBodyError(InvalidInputError):
    error_code = "invalid_comment_body"
