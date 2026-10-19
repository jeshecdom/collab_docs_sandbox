import pytest

from app.domain.exceptions import (
    EmptyFileError,
    FilenameTooLongError,
    InvalidEncodingError,
    InvalidFileTypeError,
    LineTooLongError,
    TooManyLinesError,
)
from app.services.document_upload_validator import DocumentUploadValidator

MAX_LINES = 1000
MAX_LINE_LENGTH = 500


def build_validator(
    max_document_lines: int = MAX_LINES, max_line_length: int = MAX_LINE_LENGTH
) -> DocumentUploadValidator:
    return DocumentUploadValidator(max_document_lines, max_line_length)


# --- acceptance ---


def test_a_valid_file_becomes_a_document_titled_with_its_filename() -> None:
    upload = build_validator().validate_and_normalize("meeting-notes.txt", b"First\nSecond")

    assert upload.title == "meeting-notes.txt"
    assert upload.content == "First\nSecond"


def test_the_extension_is_matched_ignoring_letter_case() -> None:
    upload = build_validator().validate_and_normalize("NOTES.TXT", b"text")

    assert upload.title == "NOTES.TXT"


def test_the_content_is_stored_verbatim_apart_from_line_endings() -> None:
    upload = build_validator().validate_and_normalize(
        "notes.txt", b"  indented\t\ttabs \n\n  trailing space  \n"
    )

    assert upload.content == "  indented\t\ttabs \n\n  trailing space  \n"


# --- FR-D2: file type and filename ---


@pytest.mark.parametrize(
    "rejected_filename",
    ["notes.md", "notes", "notes.txt.exe", "notes.txt ", "", ".tx", "no\x00ul.txt"],
)
def test_a_filename_that_is_not_a_txt_file_is_rejected(rejected_filename: str) -> None:
    with pytest.raises(InvalidFileTypeError) as raised:
        build_validator().validate_and_normalize(rejected_filename, b"text")

    assert raised.value.error_code == "invalid_file_type"


def test_a_filename_of_255_characters_is_accepted() -> None:
    filename = "a" * 251 + ".txt"

    upload = build_validator().validate_and_normalize(filename, b"text")

    assert upload.title == filename


def test_a_filename_of_256_characters_is_rejected_with_its_length_and_the_maximum() -> None:
    filename = "a" * 252 + ".txt"

    with pytest.raises(FilenameTooLongError) as raised:
        build_validator().validate_and_normalize(filename, b"text")

    assert raised.value.error_code == "filename_too_long"
    assert raised.value.details == {"length": 256, "max_length": 255}


def test_filename_length_is_counted_in_code_points() -> None:
    # 251 emoji take 1004 bytes in UTF-8 but are 251 characters.
    filename = "\U0001f600" * 251 + ".txt"

    upload = build_validator().validate_and_normalize(filename, b"text")

    assert upload.title == filename


# --- FR-D2: encoding and emptiness ---


@pytest.mark.parametrize(
    "undecodable_content",
    [b"\xff\xfe", b"caf\xe9", b"\xed\xa0\x80", b"ok \xc3"],
)
def test_content_that_is_not_valid_utf8_is_rejected(undecodable_content: bytes) -> None:
    with pytest.raises(InvalidEncodingError) as raised:
        build_validator().validate_and_normalize("notes.txt", undecodable_content)

    assert raised.value.error_code == "invalid_encoding"


def test_content_with_a_nul_character_is_rejected_because_the_database_cannot_store_it() -> None:
    with pytest.raises(InvalidEncodingError):
        build_validator().validate_and_normalize("notes.txt", b"before\x00after")


def test_an_empty_file_is_rejected() -> None:
    with pytest.raises(EmptyFileError) as raised:
        build_validator().validate_and_normalize("notes.txt", b"")

    assert raised.value.error_code == "empty_file"


def test_a_file_with_only_a_byte_order_mark_counts_as_empty() -> None:
    with pytest.raises(EmptyFileError):
        build_validator().validate_and_normalize("notes.txt", b"\xef\xbb\xbf")


def test_a_file_with_only_a_line_break_is_not_empty() -> None:
    upload = build_validator().validate_and_normalize("notes.txt", b"\r\n")

    assert upload.content == "\n"


# --- FR-D3: normalization ---


def test_crlf_line_endings_become_lf() -> None:
    upload = build_validator().validate_and_normalize("notes.txt", b"one\r\ntwo\r\nthree")

    assert upload.content == "one\ntwo\nthree"


def test_lone_cr_line_endings_become_lf() -> None:
    upload = build_validator().validate_and_normalize("notes.txt", b"one\rtwo\rthree")

    assert upload.content == "one\ntwo\nthree"


def test_mixed_line_endings_each_become_one_lf() -> None:
    upload = build_validator().validate_and_normalize("notes.txt", b"a\r\nb\rc\nd\r\r\ne")

    assert upload.content == "a\nb\nc\nd\n\ne"


def test_a_leading_byte_order_mark_is_removed() -> None:
    upload = build_validator().validate_and_normalize("notes.txt", b"\xef\xbb\xbfHello")

    assert upload.content == "Hello"


def test_a_byte_order_mark_inside_the_text_is_kept() -> None:
    upload = build_validator().validate_and_normalize("notes.txt", "Hel﻿lo".encode())

    assert upload.content == "Hel﻿lo"


# --- FR-D2: number of lines ---


def test_a_file_with_exactly_the_maximum_number_of_lines_is_accepted() -> None:
    content = "\n".join(["line"] * 3)

    upload = build_validator(max_document_lines=3).validate_and_normalize(
        "notes.txt", content.encode()
    )

    assert upload.content == content


def test_a_file_with_one_line_too_many_is_rejected_with_the_count_and_the_maximum() -> None:
    content = "\n".join(["line"] * 4)

    with pytest.raises(TooManyLinesError) as raised:
        build_validator(max_document_lines=3).validate_and_normalize("notes.txt", content.encode())

    assert raised.value.error_code == "too_many_lines"
    assert raised.value.details == {"line_count": 4, "max_lines": 3}


def test_a_final_line_break_does_not_count_as_another_line() -> None:
    content = "line\nline\nline\n"

    upload = build_validator(max_document_lines=3).validate_and_normalize(
        "notes.txt", content.encode()
    )

    assert upload.content == content


def test_lines_are_counted_after_line_endings_are_normalized() -> None:
    with pytest.raises(TooManyLinesError) as raised:
        build_validator(max_document_lines=2).validate_and_normalize(
            "notes.txt", b"one\rtwo\r\nthree"
        )

    assert raised.value.details == {"line_count": 3, "max_lines": 2}


def test_other_unicode_line_separators_do_not_break_lines() -> None:
    # Form feed, vertical tab, U+2028 and U+0085 are shown by browsers inside one line.
    content = "a\x0cb\x0bc d\u0085e"

    upload = build_validator(max_document_lines=1).validate_and_normalize(
        "notes.txt", content.encode()
    )

    assert upload.content == content


# --- FR-D2: line length, counted in code points ---


def test_a_line_of_500_emoji_is_accepted() -> None:
    content = "\U0001f600" * 500

    upload = build_validator(max_line_length=500).validate_and_normalize(
        "notes.txt", content.encode()
    )

    assert upload.content == content


def test_a_line_of_501_emoji_is_rejected() -> None:
    content = "\U0001f600" * 501

    with pytest.raises(LineTooLongError) as raised:
        build_validator(max_line_length=500).validate_and_normalize("notes.txt", content.encode())

    assert raised.value.error_code == "line_too_long"
    assert raised.value.details == {"line_number": 1, "length": 501, "max_length": 500}


def test_the_first_line_that_is_too_long_is_reported_with_its_one_based_number() -> None:
    content = "short\nalso short\n" + "x" * 11 + "\n" + "y" * 12

    with pytest.raises(LineTooLongError) as raised:
        build_validator(max_line_length=10).validate_and_normalize("notes.txt", content.encode())

    assert raised.value.details == {"line_number": 3, "length": 11, "max_length": 10}


def test_the_line_break_is_not_counted_in_the_length_of_its_line() -> None:
    content = "x" * 10 + "\r\n" + "y" * 10

    upload = build_validator(max_line_length=10).validate_and_normalize(
        "notes.txt", content.encode()
    )

    assert upload.content == "x" * 10 + "\n" + "y" * 10


# --- the order in which rules are checked follows the spec table ---


def test_a_wrong_extension_is_reported_before_a_bad_encoding() -> None:
    with pytest.raises(InvalidFileTypeError):
        build_validator().validate_and_normalize("notes.md", b"\xff")


def test_a_long_filename_is_reported_before_a_bad_encoding() -> None:
    with pytest.raises(FilenameTooLongError):
        build_validator().validate_and_normalize("a" * 300 + ".txt", b"\xff")


def test_too_many_lines_is_reported_before_a_line_that_is_too_long() -> None:
    content = "x" * 20 + "\nb\nc"

    with pytest.raises(TooManyLinesError):
        build_validator(max_document_lines=2, max_line_length=10).validate_and_normalize(
            "notes.txt", content.encode()
        )
