"""Opens many event streams against one events service, posts one comment through the REST API,
and reports how many streams received it and how long that took.

Both services must be running. The script signs up its own users, so it can run against any
database; it deletes the document it created when it finishes. It needs only httpx.

The streams are read with plain sockets rather than an HTTP client on purpose: parsing thousands
of responses in Python costs more than the server spends sending them, so the latency reported
would measure this script instead of the service.

Run it on Linux or in a container, with the open-file limit raised first (`ulimit -n 65536`):
on Windows, asyncio's selector loop handles at most about 500 connections.

    python scripts/load_check_event_streams.py --streams 2000
"""

import argparse
import asyncio
import secrets
import statistics
import sys
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

DEFAULT_REST_URL = "http://127.0.0.1:8000"
DEFAULT_EVENTS_URL = "http://127.0.0.1:8001"
DEFAULT_STREAM_COUNT = 2000
# Opening thousands of connections in the same instant overflows the server's accept queue,
# which then drops some, so the script opens them in batches of this many at a time.
DEFAULT_CONCURRENT_OPENINGS = 200
DEFAULT_TIMEOUT_IN_SECONDS = 60
POLL_INTERVAL_IN_SECONDS = 0.05
PASSWORD = "load-check-password"
STREAM_OPENED_MARKER = b": stream opened"
COMMENT_CREATED_MARKER = b"event: comment.created"
SUCCESS_STATUS_LINE = b"HTTP/1.1 200"
READ_SIZE_IN_BYTES = 65536
# Enough of the previous read to find a marker that was split between two reads.
OVERLAP_IN_BYTES = 64
DOCUMENT_TEXT = b"Hello, world!"
COMMENT_START_OFFSET = 7
COMMENT_END_OFFSET = 12
COMMENT_SELECTED_TEXT = "world"
SLOWEST_PERCENTILE = 99


@dataclass
class StreamOutcome:
    opened: bool = False
    received_comment_at: float | None = None
    error: str | None = None


def build_authorization_headers(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


async def sign_up_new_user(client: httpx.AsyncClient, rest_url: str) -> dict[str, str]:
    username = f"lc{secrets.token_hex(4)}"
    response = await client.post(
        f"{rest_url}/api/v1/auth/signup", json={"username": username, "password": PASSWORD}
    )
    response.raise_for_status()
    return build_authorization_headers(response.json()["access_token"])


async def upload_document(client: httpx.AsyncClient, rest_url: str, headers: dict[str, str]) -> int:
    response = await client.post(
        f"{rest_url}/api/v1/documents",
        files={"file": ("load-check.txt", DOCUMENT_TEXT, "text/plain")},
        headers=headers,
    )
    response.raise_for_status()
    return int(response.json()["document_id"])


async def follow_stream(
    events_url: str,
    access_token: str,
    openings_allowed: asyncio.Semaphore,
    outcome: StreamOutcome,
) -> None:
    """Holds one stream open until it has received the comment."""
    address = urlsplit(events_url)
    request = (
        f"GET {address.path} HTTP/1.1\r\n"
        f"Host: {address.netloc}\r\n"
        f"Authorization: Bearer {access_token}\r\n"
        "\r\n"
    ).encode()
    writer: asyncio.StreamWriter | None = None
    try:
        async with openings_allowed:
            reader, writer = await asyncio.open_connection(address.hostname, address.port)
            writer.write(request)
            await writer.drain()
        received = b""
        is_first_read = True
        while True:
            chunk = await reader.read(READ_SIZE_IN_BYTES)
            if not chunk:
                outcome.error = "The server closed the stream."
                return
            received += chunk
            if is_first_read and not received.startswith(SUCCESS_STATUS_LINE):
                outcome.error = f"Unexpected response: {received[:40]!r}"
                return
            is_first_read = False
            if STREAM_OPENED_MARKER in received:
                outcome.opened = True
            if COMMENT_CREATED_MARKER in received:
                outcome.received_comment_at = time.monotonic()
                return
            received = received[-OVERLAP_IN_BYTES:]
    except OSError as error:
        outcome.error = f"{type(error).__name__}: {error}"
    finally:
        if writer is not None:
            writer.close()


async def wait_until_all_streams_are_open(
    outcomes: list[StreamOutcome], timeout_in_seconds: float
) -> None:
    deadline = time.monotonic() + timeout_in_seconds
    while sum(outcome.opened for outcome in outcomes) < len(outcomes):
        if time.monotonic() > deadline:
            return
        if all(outcome.opened or outcome.error is not None for outcome in outcomes):
            return
        await asyncio.sleep(POLL_INTERVAL_IN_SECONDS)


def report(outcomes: list[StreamOutcome], comment_posted_at: float) -> bool:
    opened_count = sum(outcome.opened for outcome in outcomes)
    latencies = sorted(
        outcome.received_comment_at - comment_posted_at
        for outcome in outcomes
        if outcome.received_comment_at is not None
    )
    failures = [outcome.error for outcome in outcomes if outcome.error is not None]
    print(f"Streams requested:       {len(outcomes)}")
    print(f"Streams opened:          {opened_count}")
    print(f"Streams that got it:     {len(latencies)}")
    if latencies:
        slowest_index = max(0, len(latencies) * SLOWEST_PERCENTILE // 100 - 1)
        print(f"Latency, median:         {statistics.median(latencies) * 1000:.0f} ms")
        print(
            f"Latency, p{SLOWEST_PERCENTILE}:            {latencies[slowest_index] * 1000:.0f} ms"
        )
        print(f"Latency, slowest:        {latencies[-1] * 1000:.0f} ms")
    if failures:
        print(f"Failures:                {len(failures)} (first: {failures[0]})")
    return len(latencies) == len(outcomes)


async def run_load_check(arguments: argparse.Namespace) -> bool:
    limits = httpx.Limits(max_connections=None, max_keepalive_connections=0)
    timeout = httpx.Timeout(arguments.timeout, read=None)
    async with httpx.AsyncClient(limits=limits, timeout=timeout) as client:
        headers = await sign_up_new_user(client, arguments.rest_url)
        document_id = await upload_document(client, arguments.rest_url, headers)
        events_url = f"{arguments.events_url}/api/v1/documents/{document_id}/events"
        openings_allowed = asyncio.Semaphore(arguments.concurrent_openings)
        outcomes = [StreamOutcome() for _ in range(arguments.streams)]
        access_token = headers["Authorization"].removeprefix("Bearer ")
        followers = [
            asyncio.create_task(follow_stream(events_url, access_token, openings_allowed, outcome))
            for outcome in outcomes
        ]
        try:
            print(f"Opening {arguments.streams} streams...")
            await wait_until_all_streams_are_open(outcomes, arguments.timeout)

            comment_posted_at = time.monotonic()
            response = await client.post(
                f"{arguments.rest_url}/api/v1/documents/{document_id}/comments",
                json={
                    "start_offset": COMMENT_START_OFFSET,
                    "end_offset": COMMENT_END_OFFSET,
                    "selected_text": COMMENT_SELECTED_TEXT,
                    "body": "Load check",
                },
                headers=headers,
            )
            response.raise_for_status()
            await asyncio.wait(followers, timeout=arguments.timeout)
            return report(outcomes, comment_posted_at)
        finally:
            for follower in followers:
                follower.cancel()
            await asyncio.gather(*followers, return_exceptions=True)
            await client.delete(
                f"{arguments.rest_url}/api/v1/documents/{document_id}", headers=headers
            )


def parse_arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--rest-url", default=DEFAULT_REST_URL)
    parser.add_argument("--events-url", default=DEFAULT_EVENTS_URL)
    parser.add_argument("--streams", type=int, default=DEFAULT_STREAM_COUNT)
    parser.add_argument("--concurrent-openings", type=int, default=DEFAULT_CONCURRENT_OPENINGS)
    parser.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_IN_SECONDS,
        help="seconds to wait for the streams to open, and again for the comment to arrive",
    )
    return parser.parse_args()


def main() -> int:
    all_streams_received_the_comment = asyncio.run(run_load_check(parse_arguments()))
    return 0 if all_streams_received_the_comment else 1


if __name__ == "__main__":
    sys.exit(main())
