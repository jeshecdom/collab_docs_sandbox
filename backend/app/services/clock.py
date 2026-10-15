from abc import ABC, abstractmethod
from datetime import datetime


class Clock(ABC):
    """The only source of the current time, so time-dependent rules can be tested."""

    @abstractmethod
    def now(self) -> datetime:
        """Returns a timezone-aware moment in UTC."""
