import pytest

from app.settings import Settings
from tests.conftest import TEST_JWT_SECRET_KEY


@pytest.fixture
def test_settings(clean_database_url: str) -> Settings:
    """API tests run against the real, migrated and emptied test database."""
    return Settings.from_environment(
        {
            "DATABASE_URL": clean_database_url,
            "JWT_SECRET_KEY": TEST_JWT_SECRET_KEY,
            "REFRESH_COOKIE_SECURE": "true",
        }
    )
