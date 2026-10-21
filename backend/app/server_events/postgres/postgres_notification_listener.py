import logging
import threading
from collections.abc import Callable

import psycopg
from psycopg import sql

logger = logging.getLogger(__name__)

_INITIAL_RECONNECT_DELAY_SECONDS = 0.5
_MAXIMUM_RECONNECT_DELAY_SECONDS = 30.0
# How long a wait for notifications lasts before the thread checks whether it must stop.
_STOP_CHECK_INTERVAL_SECONDS = 1.0
_LISTENER_THREAD_NAME = "postgres-notification-listener"
_STOP_JOIN_TIMEOUT_SECONDS = 5.0
# A connection that goes silent without being closed (a firewall dropping it, a database host
# that vanished) would otherwise leave the thread waiting forever and every stream without
# events. Probing it makes the operating system report the loss within about a minute.
_KEEPALIVE_IDLE_SECONDS = 30
_KEEPALIVE_INTERVAL_SECONDS = 10
_KEEPALIVE_UNANSWERED_PROBES = 3


class PostgresNotificationListener:
    """One background thread with its own database connection that `LISTEN`s on a channel and
    hands each notification's payload to `on_notification`.

    Compromises forced by threading:

    - The thread cannot share the application's connection pool: a connection that waits for
      notifications is never available for queries, so it gets a connection of its own.
    - PostgreSQL keeps no notifications for a client that is not connected. Whenever the
      connection is lost or (re)established, `on_events_possibly_missed` runs so that the
      owner can tell its subscribers to reconnect and refetch, which is the spec's remedy for
      every gap in the stream.
    - The thread must outlive any single failure, so the loop catches every exception, logs it
      and reconnects after a growing delay instead of ending.
    """

    def __init__(
        self,
        connection_string: str,
        channel: str,
        on_notification: Callable[[str], None],
        on_events_possibly_missed: Callable[[], None],
    ) -> None:
        self._connection_string = connection_string
        self._channel = channel
        self._on_notification = on_notification
        self._on_events_possibly_missed = on_events_possibly_missed
        self._start_lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop_requested = threading.Event()
        self._listening = threading.Event()
        self._reconnect_delay_seconds = _INITIAL_RECONNECT_DELAY_SECONDS

    def start(self) -> None:
        """Starts the thread the first time; does nothing afterwards."""
        with self._start_lock:
            if self._thread is not None:
                return
            # A daemon thread, so that a worker process can exit without waiting for it.
            self._thread = threading.Thread(
                target=self._listen_until_stopped, name=_LISTENER_THREAD_NAME, daemon=True
            )
            self._thread.start()

    def wait_until_listening(self, timeout_seconds: float) -> bool:
        """Returns whether `LISTEN` is active, waiting at most `timeout_seconds` for it."""
        return self._listening.wait(timeout_seconds)

    def stop(self) -> None:
        self._stop_requested.set()
        with self._start_lock:
            thread = self._thread
        if thread is not None:
            thread.join(_STOP_JOIN_TIMEOUT_SECONDS)

    def _listen_until_stopped(self) -> None:
        while not self._stop_requested.is_set():
            try:
                self._listen_on_one_connection()
            except Exception:
                logger.warning("The event listener lost its database connection.", exc_info=True)
            self._listening.clear()
            if self._stop_requested.is_set():
                return
            # Notifications sent from now until LISTEN is active again are lost for good.
            self._notify_events_possibly_missed()
            self._stop_requested.wait(self._reconnect_delay_seconds)
            self._reconnect_delay_seconds = min(
                self._reconnect_delay_seconds * 2, _MAXIMUM_RECONNECT_DELAY_SECONDS
            )

    def _listen_on_one_connection(self) -> None:
        with psycopg.connect(
            self._connection_string,
            autocommit=True,
            keepalives=1,
            keepalives_idle=_KEEPALIVE_IDLE_SECONDS,
            keepalives_interval=_KEEPALIVE_INTERVAL_SECONDS,
            keepalives_count=_KEEPALIVE_UNANSWERED_PROBES,
        ) as connection:
            connection.execute(sql.SQL("LISTEN {}").format(sql.Identifier(self._channel)))
            # Streams opened while the thread was not listening have missed events already.
            # This runs before `_listening` is set, so a stream opened by a request that waited
            # for it is never among them.
            self._notify_events_possibly_missed()
            self._reconnect_delay_seconds = _INITIAL_RECONNECT_DELAY_SECONDS
            self._listening.set()
            while not self._stop_requested.is_set():
                # The iterator ends after the interval without a notification, which lets the
                # loop notice a stop request.
                for notification in connection.notifies(timeout=_STOP_CHECK_INTERVAL_SECONDS):
                    self._on_notification(notification.payload)

    def _notify_events_possibly_missed(self) -> None:
        try:
            self._on_events_possibly_missed()
        except Exception:
            logger.exception("Could not close the subscriptions that may have missed events.")
