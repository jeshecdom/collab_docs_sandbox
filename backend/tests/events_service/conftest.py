from collections.abc import AsyncIterator

import httpx
import pytest

from app.settings import Settings
from tests.conftest import build_settings_for_database
from tests.events_service.running_service import RunningEventsService, run_events_service


@pytest.fixture
def test_settings(clean_database_url: str) -> Settings:
    """Both applications of a test, the events service and the REST API that changes the data
    it reports, run against the real, migrated and emptied test database."""
    return build_settings_for_database(clean_database_url)


@pytest.fixture
async def events_service(test_settings: Settings) -> AsyncIterator[RunningEventsService]:
    """The events service running under uvicorn for the duration of the test."""
    async with run_events_service(test_settings) as running_service:
        yield running_service


@pytest.fixture
async def events_client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient() as client:
        yield client
