from datetime import UTC, datetime
from typing import Annotated

from pydantic import PlainSerializer

_TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def format_timestamp(moment: datetime) -> str:
    """ISO 8601 in UTC with a trailing Z and whole seconds, for example 2026-10-05T09:30:00Z."""
    return moment.astimezone(UTC).strftime(_TIMESTAMP_FORMAT)


# A response field of this type is written as `format_timestamp` does.
ApiTimestamp = Annotated[datetime, PlainSerializer(format_timestamp, return_type=str)]
