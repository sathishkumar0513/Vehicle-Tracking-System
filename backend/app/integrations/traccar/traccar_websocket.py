"""Persistent server-side Traccar WebSocket consumer.

Connects with the HTTP session cookie, ingests position messages, ignores
non-position messages until event processing is added, and reconnects with
exponential backoff. The connector, sleeping and ingester are injectable so
tests run without a real Traccar server.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

from app.integrations.traccar.traccar_events import is_position_payload
from app.services.ingestion_service import IngestionResult, ingest_traccar_position

logger = logging.getLogger(__name__)

Connector = Callable[[str, dict[str, str]], AbstractAsyncContextManager[Any]]
CookieProvider = Callable[[], Awaitable[str | None]]
Ingester = Callable[[dict[str, Any]], Awaitable[IngestionResult]]


def default_connector(url: str, headers: dict[str, str]) -> AbstractAsyncContextManager[Any]:
    from websockets.asyncio.client import connect

    return connect(
        url,
        additional_headers=headers,
        ping_interval=20,
        ping_timeout=20,
        open_timeout=10,
        max_size=2**20,
    )


class TraccarWebSocketConsumer:
    def __init__(
        self,
        *,
        url: str,
        cookie_provider: CookieProvider,
        ingester: Ingester = ingest_traccar_position,
        connector: Connector = default_connector,
        backoff_base: float = 1.0,
        backoff_max: float = 60.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.url = url
        self._cookie_provider = cookie_provider
        self._ingester = ingester
        self._connector = connector
        self._backoff_base = max(0.0, backoff_base)
        self._backoff_max = max(self._backoff_base, backoff_max)
        self._sleep = sleep

    async def handle_message(self, raw: str | bytes) -> IngestionResult | None:
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            logger.warning("Traccar websocket sent invalid JSON; ignored.")
            return None
        if not isinstance(data, dict) or not is_position_payload(data):
            return None
        try:
            return await self._ingester(data)
        except Exception:
            logger.exception(
                "Position ingestion failed for Traccar deviceId=%s", data.get("deviceId")
            )
            return None

    async def _consume_once(self, *, stop_event: asyncio.Event | None = None) -> None:
        cookie = await self._cookie_provider()
        headers = {"Cookie": cookie} if cookie else {}
        async with self._connector(self.url, headers) as connection:
            stream: AsyncIterator[str | bytes] = connection
            async for raw in stream:
                await self.handle_message(raw)
                if stop_event is not None and stop_event.is_set():
                    return

    def _backoff_delay(self, attempt: int) -> float:
        return min(self._backoff_max, self._backoff_base * (2 ** (attempt - 1)))

    async def run(
        self,
        *,
        stop_event: asyncio.Event | None = None,
        max_attempts: int | None = None,
    ) -> None:
        """Consume until stopped. max_attempts limits connection attempts (for tests)."""
        attempts = 0
        while True:
            if stop_event is not None and stop_event.is_set():
                return
            try:
                await self._consume_once(stop_event=stop_event)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                attempts += 1
                logger.warning(
                    "Traccar websocket error (%s); connection attempt %d failed.",
                    type(exc).__name__,
                    attempts,
                )
                if max_attempts is not None and attempts >= max_attempts:
                    return
                await self._sleep(self._backoff_delay(attempts))
                continue

            # The stream ended cleanly (server restart or network drop).
            attempts += 1
            if max_attempts is not None and attempts >= max_attempts:
                return
            if stop_event is not None and stop_event.is_set():
                return
            await self._sleep(self._backoff_delay(attempts))
