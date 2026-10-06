"""Typed application settings, read once from environment variables."""

from collections.abc import Mapping
from dataclasses import dataclass

DEFAULT_ACCESS_TOKEN_LIFETIME_MINUTES = 15
DEFAULT_REFRESH_TOKEN_LIFETIME_DAYS = 7
DEFAULT_MAX_UPLOAD_BYTES = 2 * 1024 * 1024
DEFAULT_MAX_DOCUMENT_LINES = 1000
DEFAULT_MAX_LINE_LENGTH = 500

_TRUE_TEXT_VALUES = frozenset({"true", "1", "yes"})
_FALSE_TEXT_VALUES = frozenset({"false", "0", "no"})


class ConfigurationError(RuntimeError):
    """Raised at startup when the environment does not describe a valid configuration."""


@dataclass(frozen=True)
class Settings:
    database_url: str
    jwt_secret_key: str
    access_token_lifetime_minutes: int
    refresh_token_lifetime_days: int
    max_upload_bytes: int
    max_document_lines: int
    max_line_length: int
    cors_allowed_origins: tuple[str, ...]
    refresh_cookie_secure: bool

    @classmethod
    def from_environment(cls, environment: Mapping[str, str]) -> "Settings":
        return cls(
            database_url=_read_required_text(environment, "DATABASE_URL"),
            jwt_secret_key=_read_required_text(environment, "JWT_SECRET_KEY"),
            access_token_lifetime_minutes=_read_positive_integer(
                environment,
                "ACCESS_TOKEN_LIFETIME_MINUTES",
                DEFAULT_ACCESS_TOKEN_LIFETIME_MINUTES,
            ),
            refresh_token_lifetime_days=_read_positive_integer(
                environment,
                "REFRESH_TOKEN_LIFETIME_DAYS",
                DEFAULT_REFRESH_TOKEN_LIFETIME_DAYS,
            ),
            max_upload_bytes=_read_positive_integer(
                environment, "MAX_UPLOAD_BYTES", DEFAULT_MAX_UPLOAD_BYTES
            ),
            max_document_lines=_read_positive_integer(
                environment, "MAX_DOCUMENT_LINES", DEFAULT_MAX_DOCUMENT_LINES
            ),
            max_line_length=_read_positive_integer(
                environment, "MAX_LINE_LENGTH", DEFAULT_MAX_LINE_LENGTH
            ),
            cors_allowed_origins=_read_comma_separated_list(environment, "CORS_ALLOWED_ORIGINS"),
            refresh_cookie_secure=_read_boolean(environment, "REFRESH_COOKIE_SECURE", True),
        )


def _read_required_text(environment: Mapping[str, str], variable_name: str) -> str:
    value = environment.get(variable_name, "").strip()
    if not value:
        raise ConfigurationError(f"Environment variable {variable_name} is required.")
    return value


def _read_positive_integer(
    environment: Mapping[str, str], variable_name: str, default_value: int
) -> int:
    raw_value = environment.get(variable_name, "").strip()
    if not raw_value:
        return default_value
    try:
        parsed_value = int(raw_value)
    except ValueError:
        raise ConfigurationError(
            f"Environment variable {variable_name} must be an integer."
        ) from None
    if parsed_value <= 0:
        raise ConfigurationError(f"Environment variable {variable_name} must be positive.")
    return parsed_value


def _read_boolean(environment: Mapping[str, str], variable_name: str, default_value: bool) -> bool:
    raw_value = environment.get(variable_name, "").strip().lower()
    if not raw_value:
        return default_value
    if raw_value in _TRUE_TEXT_VALUES:
        return True
    if raw_value in _FALSE_TEXT_VALUES:
        return False
    raise ConfigurationError(f"Environment variable {variable_name} must be true or false.")


def _read_comma_separated_list(
    environment: Mapping[str, str], variable_name: str
) -> tuple[str, ...]:
    raw_value = environment.get(variable_name, "")
    return tuple(item.strip() for item in raw_value.split(",") if item.strip())
