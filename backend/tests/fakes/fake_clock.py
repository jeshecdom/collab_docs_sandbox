from datetime import datetime, timedelta

from app.services.clock import Clock


class FakeClock(Clock):
    """Stands still until a test moves it."""

    def __init__(self, current_time: datetime) -> None:
        self._current_time = current_time

    def now(self) -> datetime:
        return self._current_time

    def advance(self, duration: timedelta) -> None:
        self._current_time += duration
