import asyncio
import sys


def require_event_loop_supported_by_psycopg() -> None:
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
            "Start it with: uvicorn app.events_application:create_events_app --factory "
            "--loop asyncio:SelectorEventLoop"
        )
