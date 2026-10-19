"""Constants that state a business rule of the domain, such as a size limit or a format.

Everything that checks or stores the same rule imports it from here, so the rule is written
once: the services that validate input, and the ORM models and migrations that mirror it as
database constraints. Constants that are only an implementation detail of one module do not
belong here; they stay in that module with a leading underscore.
"""

USERNAME_MAX_LENGTH = 20
# A regular expression without anchors: Python code matches it with `fullmatch`, and the
# database check constraint adds `^` and `$`.
USERNAME_PATTERN = rf"[A-Za-z0-9_-]{{1,{USERNAME_MAX_LENGTH}}}"

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_LENGTH = 128

DOCUMENT_TITLE_MAX_LENGTH = 255
# Compared ignoring letter case, so "NOTES.TXT" is accepted.
DOCUMENT_FILE_EXTENSION = ".txt"

COMMENT_BODY_MIN_LENGTH = 1
COMMENT_BODY_MAX_LENGTH = 2000

# Length of a SHA-256 digest in hexadecimal.
TOKEN_HASH_LENGTH = 64
