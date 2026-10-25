from collections.abc import AsyncIterator

import httpx
import pytest

from app.settings import Settings
from tests.api.events_service import RunningEventsService, run_events_service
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


@pytest.fixture
async def events_service(test_settings: Settings) -> AsyncIterator[RunningEventsService]:
    """The events service running under uvicorn for the duration of the test."""
    async with run_events_service(test_settings) as running_service:
        yield running_service


@pytest.fixture
async def events_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client
