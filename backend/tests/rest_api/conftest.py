import pytest

from app.settings import Settings
from tests.conftest import build_settings_for_database


@pytest.fixture
def test_settings(clean_database_url: str) -> Settings:
    """API tests run against the real, migrated and emptied test database."""
    return build_settings_for_database(clean_database_url)
