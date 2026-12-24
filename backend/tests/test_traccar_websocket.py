"""Traccar WebSocket consumer tests with a fake connection (no real network)."""

from __future__ import annotations

import asyncio
import json

from app.integrations.traccar.traccar_websocket import TraccarWebSocketConsumer
from app.services.ingestion_service import IngestionResult

POSITION_A = {
    "id": 1,
    "deviceId": 501,
    "fixTime": "2026-12-24T11:59:00Z",
    "latitude": 12.9,
    "longitude": 77.5,
    "speed": 4.0,
    "attributes": {},
}
POSITION_B = {
    "id": 2,
    "deviceId": 501,
    "fixTime": "2026-12-24T11:59:10Z",
    "latitude": 12.91,
    "longitude": 77.51,
    "speed": 5.0,
    "attributes": {},
}
EVENT_MESSAGE = {"type": "deviceOnline", "deviceId": 501, "eventTime": "2026-12-24T11:59:00Z"}


class FakeConnection:
    def __init__(self, messages: list[str]) -> None:
        self._messages = list(messages)

    async def __aenter__(self) -> "FakeConnection":
        return self

    async def __aexit__(self, *exc_info) -> bool:
        return False

    def __aiter__(self):
        return self._iterate()

    async def _iterate(self):
        for message in self._messages:
            yield message


async def _cookie() -> str:
    return "JSESSIONID=test-session"


async def _no_sleep(_delay: float) -> None:
    return None


async def test_handle_message_ingests_positions_and_skips_other_messages():
    ingested: list[dict] = []

    async def fake_ingest(payload: dict) -> IngestionResult:
        ingested.append(payload)
        return IngestionResult(status="ingested")

    consumer = TraccarWebSocketConsumer(
        url="ws://traccar.local/api/socket",
        cookie_provider=_cookie,
        ingester=fake_ingest,
    )
    result = await consumer.handle_message(json.dumps(POSITION_A))
    assert result is not None
    assert result.status == "ingested"
    assert ingested == [POSITION_A]

    assert await consumer.handle_message(json.dumps(EVENT_MESSAGE)) is None
    assert await consumer.handle_message("not-json") is None
    assert await consumer.handle_message(json.dumps(["not", "an", "object"])) is None
    assert ingested == [POSITION_A]


async def test_handle_message_swallows_ingester_errors_and_keeps_consuming():
    calls: list[int] = []

    async def flaky_ingest(payload: dict) -> IngestionResult:
        calls.append(payload["id"])
        if payload["id"] == 1:
            raise RuntimeError("database temporarily down")
        return IngestionResult(status="ingested")

    consumer = TraccarWebSocketConsumer(
        url="ws://traccar.local/api/socket",
        cookie_provider=_cookie,
        ingester=flaky_ingest,
    )
    assert await consumer.handle_message(json.dumps(POSITION_A)) is None
    result = await consumer.handle_message(json.dumps(POSITION_B))
    assert result is not None
    assert result.status == "ingested"
    assert calls == [1, 2]


async def test_consumer_sends_cookie_ingests_positions_and_stops():
    stop_event = asyncio.Event()
    seen: dict[str, object] = {}

    def connector(url: str, headers: dict[str, str]):
        seen["url"] = url
        seen["headers"] = headers
        return FakeConnection(
            [json.dumps(POSITION_A), json.dumps(EVENT_MESSAGE), "broken-json"]
        )

    async def fake_ingest(payload: dict) -> IngestionResult:
        stop_event.set()
        return IngestionResult(status="ingested")

    consumer = TraccarWebSocketConsumer(
        url="ws://traccar.local/api/socket",
        cookie_provider=_cookie,
        ingester=fake_ingest,
        connector=connector,
        sleep=_no_sleep,
    )
    await consumer.run(stop_event=stop_event, max_attempts=1)
    assert seen["url"] == "ws://traccar.local/api/socket"
    assert seen["headers"] == {"Cookie": "JSESSIONID=test-session"}


async def test_consumer_reconnects_with_exponential_backoff():
    stop_event = asyncio.Event()
    sleeps: list[float] = []
    ingested: list[int] = []
    attempts = {"count": 0}

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    def connector(url: str, headers: dict[str, str]):
        attempts["count"] += 1
        if attempts["count"] <= 2:
            raise OSError("connection refused")
        return FakeConnection([json.dumps(POSITION_A)])

    async def fake_ingest(payload: dict) -> IngestionResult:
        ingested.append(payload["id"])
        stop_event.set()
        return IngestionResult(status="ingested")

    consumer = TraccarWebSocketConsumer(
        url="ws://traccar.local/api/socket",
        cookie_provider=_cookie,
        ingester=fake_ingest,
        connector=connector,
        backoff_base=1.0,
        backoff_max=30.0,
        sleep=fake_sleep,
    )
    await consumer.run(stop_event=stop_event, max_attempts=3)
    assert attempts["count"] == 3
    assert sleeps == [1.0, 2.0]
    assert ingested == [1]


async def test_consumer_stops_after_max_attempts_and_caps_backoff():
    sleeps: list[float] = []
    attempts = {"count": 0}

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    def always_failing_connector(url: str, headers: dict[str, str]):
        attempts["count"] += 1
        raise OSError("still down")

    consumer = TraccarWebSocketConsumer(
        url="ws://traccar.local/api/socket",
        cookie_provider=_cookie,
        connector=always_failing_connector,
        backoff_base=10.0,
        backoff_max=15.0,
        sleep=fake_sleep,
    )
    await consumer.run(max_attempts=3)
    assert attempts["count"] == 3
    assert sleeps == [10.0, 15.0]


async def test_consumer_without_cookie_sends_no_cookie_header():
    seen: dict[str, object] = {}

    async def no_cookie() -> None:
        return None

    def connector(url: str, headers: dict[str, str]):
        seen["headers"] = headers
        return FakeConnection([])

    async def fake_ingest(payload: dict) -> IngestionResult:
        raise AssertionError("No messages were sent.")

    consumer = TraccarWebSocketConsumer(
        url="ws://traccar.local/api/socket",
        cookie_provider=no_cookie,
        ingester=fake_ingest,
        connector=connector,
        sleep=_no_sleep,
    )
    await consumer.run(max_attempts=1)
    assert seen["headers"] == {}
