"""Runs the events service under uvicorn on a free local port, inside the event loop of the test,
and reads its streams with httpx.

A real server is used because an in-process ASGI transport may collect a whole response before
handing it over, which an endless stream never finishes. The REST API of the same test runs
through Flask's test client, which blocks the loop for the few milliseconds a request lasts; that
is harmless here because nothing else needs the loop during a request.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import httpx
import uvicorn
from starlette.applications import Starlette

from app.events_application import create_events_app
from app.events_application.container import EventsContainer
from app.events_application.container_access import CONTAINER_STATE_KEY
from app.settings import Settings
from tests.api.document_requests import DOCUMENTS_PATH, SignedUpUser

STARTUP_TIMEOUT_IN_SECONDS = 10
SHUTDOWN_TIMEOUT_IN_SECONDS = 15
# Streams still open when the server stops are cancelled after this long.
GRACEFUL_SHUTDOWN_TIMEOUT_IN_SECONDS = 2
READ_TIMEOUT_IN_SECONDS = 10
POLL_INTERVAL_IN_SECONDS = 0.02


@dataclass(frozen=True)
class RunningEventsService:
    base_url: str
    server: uvicorn.Server
    application: Starlette

    @property
    def container(self) -> EventsContainer:
        container: EventsContainer = getattr(self.application.state, CONTAINER_STATE_KEY)
        return container

    def count_open_subscriptions(self) -> int:
        return self.container.event_broadcaster.count_open_subscriptions()

    def events_url(self, document_id: int) -> str:
        return f"{self.base_url}{DOCUMENTS_PATH}/{document_id}/events"


@asynccontextmanager
async def run_events_service(settings: Settings) -> AsyncIterator[RunningEventsService]:
    application = create_events_app(settings)
    config = uvicorn.Config(
        application,
        host="127.0.0.1",
        port=0,
        lifespan="on",
        log_level="warning",
        timeout_graceful_shutdown=GRACEFUL_SHUTDOWN_TIMEOUT_IN_SECONDS,
    )
    server = uvicorn.Server(config)
    serving = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(STARTUP_TIMEOUT_IN_SECONDS):
            while not server.started:
                if serving.done():
                    serving.result()
                await asyncio.sleep(POLL_INTERVAL_IN_SECONDS)
        port = server.servers[0].sockets[0].getsockname()[1]
        yield RunningEventsService(f"http://127.0.0.1:{port}", server, application)
    finally:
        server.should_exit = True
        async with asyncio.timeout(SHUTDOWN_TIMEOUT_IN_SECONDS):
            await serving


class StreamEndedError(Exception):
    """The server closed the stream while the test was waiting for the next frame."""


class EventStream:
    """One open event stream, read frame by frame.

    A frame is a block of lines ended by a blank line, the unit of the SSE format. Comment
    frames (the opening line and heartbeats) and event frames are returned alike.
    """

    def __init__(self, response: httpx.Response) -> None:
        self._response = response
        self._lines = response.aiter_lines()

    async def read_frame(self) -> str:
        lines: list[str] = []
        async with asyncio.timeout(READ_TIMEOUT_IN_SECONDS):
            while True:
                try:
                    line = await anext(self._lines)
                except StopAsyncIteration:
                    raise StreamEndedError("The stream ended.") from None
                if line == "":
                    return "\n".join(lines)
                lines.append(line)

    async def read_event(self) -> tuple[str, dict[str, Any]]:
        frame = await self.read_frame()
        event_line, data_line = frame.split("\n")
        assert event_line.startswith("event: ")
        assert data_line.startswith("data: ")
        return event_line.removeprefix("event: "), json.loads(data_line.removeprefix("data: "))

    async def wait_until_closed_by_server(self) -> None:
        async with asyncio.timeout(READ_TIMEOUT_IN_SECONDS):
            try:
                await anext(self._lines)
            except StopAsyncIteration:
                return
        raise AssertionError("The server sent more after the stream should have ended.")

    async def close(self) -> None:
        await self._response.aclose()

    @property
    def headers(self) -> httpx.Headers:
        return self._response.headers


async def open_event_stream(
    client: httpx.AsyncClient, service: RunningEventsService, user: SignedUpUser, document_id: int
) -> EventStream:
    request = client.build_request(
        "GET", service.events_url(document_id), headers=user.authorization_headers
    )
    response = await client.send(request, stream=True)
    assert response.status_code == 200, await response.aread()
    return EventStream(response)


async def wait_until(condition: Any, description: str) -> None:
    """Polls until `condition()` is true, for things the server does on its own schedule."""
    try:
        async with asyncio.timeout(READ_TIMEOUT_IN_SECONDS):
            while not condition():
                await asyncio.sleep(POLL_INTERVAL_IN_SECONDS)
    except TimeoutError:
        raise AssertionError(f"Never happened: {description}") from None
