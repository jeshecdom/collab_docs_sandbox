import pytest

from app.settings import (
    DEFAULT_ACCESS_TOKEN_LIFETIME_MINUTES,
    DEFAULT_MAX_DOCUMENT_LINES,
    DEFAULT_MAX_LINE_LENGTH,
    DEFAULT_MAX_UPLOAD_BYTES,
    DEFAULT_REFRESH_TOKEN_LIFETIME_DAYS,
    ConfigurationError,
    Settings,
)

MINIMAL_ENVIRONMENT = {"DATABASE_URL": "postgresql+psycopg://u:p@h/d", "JWT_SECRET_KEY": "secret"}


def test_defaults_are_applied_when_optional_variables_are_missing() -> None:
    settings = Settings.from_environment(MINIMAL_ENVIRONMENT)

    assert settings.access_token_lifetime_minutes == DEFAULT_ACCESS_TOKEN_LIFETIME_MINUTES
    assert settings.refresh_token_lifetime_days == DEFAULT_REFRESH_TOKEN_LIFETIME_DAYS
    assert settings.max_upload_bytes == DEFAULT_MAX_UPLOAD_BYTES
    assert settings.max_document_lines == DEFAULT_MAX_DOCUMENT_LINES
    assert settings.max_line_length == DEFAULT_MAX_LINE_LENGTH
    assert settings.cors_allowed_origins == ()
    assert settings.refresh_cookie_secure is True


def test_optional_variables_override_defaults() -> None:
    settings = Settings.from_environment(
        {
            **MINIMAL_ENVIRONMENT,
            "ACCESS_TOKEN_LIFETIME_MINUTES": "5",
            "REFRESH_TOKEN_LIFETIME_DAYS": "30",
            "MAX_UPLOAD_BYTES": "1024",
            "MAX_DOCUMENT_LINES": "50",
            "MAX_LINE_LENGTH": "80",
            "CORS_ALLOWED_ORIGINS": "http://a.example, http://b.example",
            "REFRESH_COOKIE_SECURE": "false",
        }
    )

    assert settings.access_token_lifetime_minutes == 5
    assert settings.refresh_token_lifetime_days == 30
    assert settings.max_upload_bytes == 1024
    assert settings.max_document_lines == 50
    assert settings.max_line_length == 80
    assert settings.cors_allowed_origins == ("http://a.example", "http://b.example")
    assert settings.refresh_cookie_secure is False


@pytest.mark.parametrize("accepted_true_value", ["true", "1", "yes", "TRUE", " Yes "])
def test_refresh_cookie_secure_accepts_truthy_values(accepted_true_value: str) -> None:
    settings = Settings.from_environment(
        {**MINIMAL_ENVIRONMENT, "REFRESH_COOKIE_SECURE": accepted_true_value}
    )

    assert settings.refresh_cookie_secure is True


@pytest.mark.parametrize("accepted_false_value", ["false", "0", "no", "FALSE", " No "])
def test_refresh_cookie_secure_accepts_falsy_values(accepted_false_value: str) -> None:
    settings = Settings.from_environment(
        {**MINIMAL_ENVIRONMENT, "REFRESH_COOKIE_SECURE": accepted_false_value}
    )

    assert settings.refresh_cookie_secure is False


@pytest.mark.parametrize("missing_variable", ["DATABASE_URL", "JWT_SECRET_KEY"])
def test_required_variables_must_be_present(missing_variable: str) -> None:
    environment = {k: v for k, v in MINIMAL_ENVIRONMENT.items() if k != missing_variable}

    with pytest.raises(ConfigurationError, match=missing_variable):
        Settings.from_environment(environment)


@pytest.mark.parametrize(
    "variable_name",
    [
        "ACCESS_TOKEN_LIFETIME_MINUTES",
        "REFRESH_TOKEN_LIFETIME_DAYS",
        "MAX_UPLOAD_BYTES",
        "MAX_DOCUMENT_LINES",
        "MAX_LINE_LENGTH",
    ],
)
@pytest.mark.parametrize("invalid_value", ["lots", "0", "-5"])
def test_invalid_integer_values_are_rejected(variable_name: str, invalid_value: str) -> None:
    with pytest.raises(ConfigurationError, match=variable_name):
        Settings.from_environment({**MINIMAL_ENVIRONMENT, variable_name: invalid_value})


def test_invalid_boolean_value_is_rejected() -> None:
    with pytest.raises(ConfigurationError, match="REFRESH_COOKIE_SECURE"):
        Settings.from_environment({**MINIMAL_ENVIRONMENT, "REFRESH_COOKIE_SECURE": "maybe"})
