"""Starlette application factory of the events service."""

import asyncio
import os
import sys
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.routing import Route

from app.events_service.container import build_events_container
from app.events_service.container_access import CONTAINER_STATE_KEY
from app.events_service.error_handlers import ERROR_HANDLERS
from app.events_service.events_endpoint import stream_document_events
from app.http_shared.url_prefixes import DOCUMENTS_URL_PREFIX
from app.settings import Settings

EVENTS_PATH = f"{DOCUMENTS_URL_PREFIX}/{{document_id:int}}/events"


def create_events_app(settings: Settings | None = None) -> Starlette:
    """Build the app; `settings` is injectable so tests need no environment."""
    resolved_settings = settings or Settings.from_environment(os.environ)
    container = build_events_container(resolved_settings)

    @asynccontextmanager
    async def run_listener_while_serving(_app: Starlette) -> AsyncGenerator[None]:
        _require_event_loop_supported_by_psycopg()
        # Started with the application, so that the first viewer does not wait for it.
        container.event_broadcaster.start()
        try:
            yield
        finally:
            # Also ends every stream still open, so that clients reconnect to the next process.
            await container.event_broadcaster.stop()

    events_app = Starlette(
        routes=[Route(EVENTS_PATH, stream_document_events, methods=["GET"])],
        exception_handlers=ERROR_HANDLERS,
        lifespan=run_listener_while_serving,
    )
    setattr(events_app.state, CONTAINER_STATE_KEY, container)
    return events_app


def _require_event_loop_supported_by_psycopg() -> None:
    """Fails at startup, with the remedy, instead of letting the listener retry in vain.

    psycopg's asynchronous connections need an event loop built on selectors. Every loop on
    Linux and macOS is one, but on Windows asyncio defaults to `ProactorEventLoop`, which
    psycopg refuses.
    """
    if sys.platform == "win32" and not isinstance(
        asyncio.get_running_loop(), asyncio.SelectorEventLoop
    ):
        raise RuntimeError(
            "The events service needs a selector event loop on Windows. "
            "Start it with: uvicorn app.events_service:create_events_app --factory "
            "--loop asyncio:SelectorEventLoop"
        )
