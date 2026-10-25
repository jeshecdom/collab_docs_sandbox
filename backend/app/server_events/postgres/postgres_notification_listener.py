import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable

import psycopg
from psycopg import sql

logger = logging.getLogger(__name__)

_INITIAL_RECONNECT_DELAY_SECONDS = 0.5
_MAXIMUM_RECONNECT_DELAY_SECONDS = 30.0
_LISTENER_TASK_NAME = "postgres-notification-listener"
# A connection that goes silent without being closed (a firewall dropping it, a database host
# that vanished) would otherwise leave the task waiting forever and every stream without
# events. Probing it makes the operating system report the loss within about a minute.
_KEEPALIVE_IDLE_SECONDS = 30
_KEEPALIVE_INTERVAL_SECONDS = 10
_KEEPALIVE_UNANSWERED_PROBES = 3


class PostgresNotificationListener:
    """One asyncio task with its own database connection that `LISTEN`s on a channel and hands
    each notification's payload to `on_notification`.

    Compromises:

    - The task cannot share the application's connection pool: a connection that waits for
      notifications is never available for queries, so it gets a connection of its own. It is
      an asynchronous psycopg connection, which needs an event loop built on selectors (on
      Windows, not the default `ProactorEventLoop`; see the README).
    - Notifications are handled one at a time and in order, so a slow handler delays the ones
      behind it. PostgreSQL queues them meanwhile, and the order of events matters more to
      the clients than the latency of a single one.
    - PostgreSQL keeps no notifications for a client that is not connected. Whenever the
      connection is lost or (re)established, `on_events_possibly_missed` runs so that the owner
      can tell its subscribers to reconnect and refetch, which is the spec's remedy for every
      gap in the stream.
    - The task must outlive any single failure, so the loop catches every exception, logs it
      and reconnects after a growing delay instead of ending. Only cancellation ends it.
    """

    def __init__(
        self,
        connection_string: str,
        channel: str,
        on_notification: Callable[[str], Awaitable[None]],
        on_events_possibly_missed: Callable[[], None],
    ) -> None:
        self._connection_string = connection_string
        self._channel = channel
        self._on_notification = on_notification
        self._on_events_possibly_missed = on_events_possibly_missed
        self._task: asyncio.Task[None] | None = None
        self._listening = asyncio.Event()
        self._reconnect_delay_seconds = _INITIAL_RECONNECT_DELAY_SECONDS

    def start(self) -> None:
        """Starts the task on the running event loop; does nothing if it is already running."""
        if self._task is None:
            self._task = asyncio.create_task(
                self._listen_until_cancelled(), name=_LISTENER_TASK_NAME
            )

    async def wait_until_listening(self, timeout_seconds: float) -> bool:
        """Returns whether `LISTEN` is active, waiting at most `timeout_seconds` for it."""
        try:
            async with asyncio.timeout(timeout_seconds):
                await self._listening.wait()
        except TimeoutError:
            return False
        return True

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    async def _listen_until_cancelled(self) -> None:
        try:
            while True:
                try:
                    await self._listen_on_one_connection()
                except Exception:
                    logger.warning(
                        "The event listener lost its database connection.", exc_info=True
                    )
                self._listening.clear()
                # Notifications sent from now until LISTEN is active again are lost for good.
                self._notify_events_possibly_missed()
                await asyncio.sleep(self._reconnect_delay_seconds)
                self._reconnect_delay_seconds = min(
                    self._reconnect_delay_seconds * 2, _MAXIMUM_RECONNECT_DELAY_SECONDS
                )
        finally:
            self._listening.clear()

    async def _listen_on_one_connection(self) -> None:
        async with await psycopg.AsyncConnection.connect(
            self._connection_string,
            autocommit=True,
            keepalives=1,
            keepalives_idle=_KEEPALIVE_IDLE_SECONDS,
            keepalives_interval=_KEEPALIVE_INTERVAL_SECONDS,
            keepalives_count=_KEEPALIVE_UNANSWERED_PROBES,
        ) as connection:
            await connection.execute(sql.SQL("LISTEN {}").format(sql.Identifier(self._channel)))
            # Streams opened while the task was not listening have missed events already.
            # This runs before `_listening` is set, so a stream opened by a request that waited
            # for it is never among them.
            self._notify_events_possibly_missed()
            self._reconnect_delay_seconds = _INITIAL_RECONNECT_DELAY_SECONDS
            self._listening.set()
            async for notification in connection.notifies():
                await self._on_notification(notification.payload)

    def _notify_events_possibly_missed(self) -> None:
        try:
            self._on_events_possibly_missed()
        except Exception:
            logger.exception("Could not close the subscriptions that may have missed events.")
