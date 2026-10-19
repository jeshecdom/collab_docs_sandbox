from dataclasses import dataclass

from app.domain.constants import DOCUMENT_FILE_EXTENSION, DOCUMENT_TITLE_MAX_LENGTH
from app.domain.exceptions import (
    EmptyFileError,
    FilenameTooLongError,
    InvalidEncodingError,
    InvalidFileTypeError,
    LineTooLongError,
    TooManyLinesError,
)

_LINE_FEED = "\n"
_CARRIAGE_RETURN = "\r"
_CARRIAGE_RETURN_LINE_FEED = "\r\n"
_BYTE_ORDER_MARK = "﻿"
# PostgreSQL text cannot hold NUL, although it is valid UTF-8.
_NUL = "\x00"


@dataclass(frozen=True)
class ValidatedUpload:
    title: str
    # Normalized text: LF line endings, no byte-order mark. Offsets refer to this text.
    content: str


class DocumentUploadValidator:
    """All rules for accepting an uploaded file (FR-D2) and the normalization of its text
    (FR-D3), in one place so that no other class needs to know the upload rules.

    The checks run in the order the spec lists them, so a file that breaks several rules is
    always reported with the same error.
    """

    def __init__(self, max_document_lines: int, max_line_length: int) -> None:
        self._max_document_lines = max_document_lines
        self._max_line_length = max_line_length

    def validate_and_normalize(self, filename: str, raw_content: bytes) -> ValidatedUpload:
        self._require_txt_extension(filename)
        self._require_filename_within_limit(filename)
        content = _normalize_line_endings(_decode_as_text(raw_content))
        if not content:
            raise EmptyFileError("The file is empty.")
        self._require_lines_within_limits(content)
        return ValidatedUpload(title=filename, content=content)

    def _require_txt_extension(self, filename: str) -> None:
        # A NUL can only come from a hand-made request and PostgreSQL could not store it in the
        # title, so such a name is treated as not being a valid .txt file name.
        if not filename.lower().endswith(DOCUMENT_FILE_EXTENSION) or _NUL in filename:
            raise InvalidFileTypeError(f"Only {DOCUMENT_FILE_EXTENSION} files can be uploaded.")

    def _require_filename_within_limit(self, filename: str) -> None:
        # len() counts Unicode code points, which is how the spec counts characters.
        if len(filename) > DOCUMENT_TITLE_MAX_LENGTH:
            raise FilenameTooLongError(
                f"The file name has {len(filename)} characters; "
                f"the maximum is {DOCUMENT_TITLE_MAX_LENGTH}.",
                {"length": len(filename), "max_length": DOCUMENT_TITLE_MAX_LENGTH},
            )

    def _require_lines_within_limits(self, content: str) -> None:
        # Split on LF only, not with str.splitlines(), which also breaks lines at characters such
        # as form feed and U+2028 that the browser shows as part of a line.
        lines = content.split(_LINE_FEED)
        if lines[-1] == "":
            # A final line feed ends the last line; it does not start another one.
            lines.pop()
        if len(lines) > self._max_document_lines:
            raise TooManyLinesError(
                f"The file has {len(lines)} lines; the maximum is {self._max_document_lines}.",
                {"line_count": len(lines), "max_lines": self._max_document_lines},
            )
        for line_number, line in enumerate(lines, start=1):
            if len(line) > self._max_line_length:
                raise LineTooLongError(
                    f"Line {line_number} has {len(line)} characters; "
                    f"the maximum is {self._max_line_length}.",
                    {
                        "line_number": line_number,
                        "length": len(line),
                        "max_length": self._max_line_length,
                    },
                )


def _decode_as_text(raw_content: bytes) -> str:
    try:
        text = raw_content.decode("utf-8")
    except UnicodeDecodeError:
        raise InvalidEncodingError("The file is not valid UTF-8 text.") from None
    if _NUL in text:
        raise InvalidEncodingError("The file contains a NUL character, which cannot be stored.")
    # Browsers drop a leading byte-order mark when they decode the text, so keeping it here
    # would shift every offset the client computes by one.
    return text.removeprefix(_BYTE_ORDER_MARK)


def _normalize_line_endings(text: str) -> str:
    # CRLF first, so that its two characters become one line feed instead of two.
    return text.replace(_CARRIAGE_RETURN_LINE_FEED, _LINE_FEED).replace(
        _CARRIAGE_RETURN, _LINE_FEED
    )
