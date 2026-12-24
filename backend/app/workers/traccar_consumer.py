"""Standalone Traccar WebSocket consumer worker.

Run from backend/ after setting TRACCAR_ENABLED=true and valid Traccar credentials:

    .venv/Scripts/python -m app.workers.traccar_consumer

One consumer per deployment reads live positions for all tenants and stores
them through `ingestion_service.ingest_traccar_position`.
"""

from __future__ import annotations

import asyncio
import logging
import signal

from app.core.config import Settings, get_settings
from app.core.db import dispose_engine
from app.integrations.traccar.traccar_client import TraccarClient
from app.integrations.traccar.traccar_websocket import TraccarWebSocketConsumer
from app.services.ingestion_service import ingest_traccar_position

logger = logging.getLogger(__name__)


def build_consumer(settings: Settings) -> tuple[TraccarWebSocketConsumer, TraccarClient]:
    client = TraccarClient(
        base_url=settings.traccar_base_url,
        email=settings.traccar_admin_email,
        password=settings.traccar_admin_password,
        timeout=settings.traccar_api_timeout_seconds,
        max_retries=settings.traccar_client_retries,
        backoff_base=settings.traccar_client_backoff_seconds,
    )
    consumer = TraccarWebSocketConsumer(
        url=settings.traccar_ws_url,
        cookie_provider=client.websocket_cookie,
        ingester=ingest_traccar_position,
        backoff_base=settings.traccar_ws_backoff_base_seconds,
        backoff_max=settings.traccar_ws_backoff_max_seconds,
    )
    return consumer, client


async def main() -> None:
    settings = get_settings()
    if not settings.traccar_enabled:
        raise SystemExit("TRACCAR_ENABLED must be true to run the Traccar consumer.")
    if not settings.traccar_admin_email or not settings.traccar_admin_password:
        raise SystemExit("Traccar admin credentials are not configured.")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass  # Windows event loop does not support signal handlers.

    consumer, client = build_consumer(settings)
    logger.info("Traccar consumer started.")
    try:
        await consumer.run(stop_event=stop_event)
    finally:
        await client.close()
        await dispose_engine()
        logger.info("Traccar consumer stopped.")


if __name__ == "__main__":
    asyncio.run(main())
