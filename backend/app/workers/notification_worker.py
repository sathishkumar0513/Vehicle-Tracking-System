"""Standalone periodic notification worker.

Run from backend/:

    .venv/Scripts/python -m app.workers.notification_worker

Every `NOTIFICATION_SCAN_SECONDS` (default 15 s) the worker dispatches pending
notification records for active companies under tenant RLS and writes one
delivery log per attempt. In-app notifications are marked sent. Email, SMS and
WhatsApp have no provider in Phase 1, so their attempts are logged as failed
and the notification is marked failed.
"""

from __future__ import annotations

import asyncio
import logging
import signal

from app.core.config import get_settings
from app.core.db import dispose_engine
from app.services.notification_service import dispatch_pending_notifications

logger = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    interval = max(1, settings.notification_scan_seconds)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass  # Windows event loop does not support signal handlers.

    logger.info("Notification worker started; scan every %s s.", interval)
    try:
        while not stop_event.is_set():
            try:
                dispatched = await dispatch_pending_notifications()
                if dispatched:
                    logger.info("Notification scan attempted %s item(s).", dispatched)
            except Exception:
                logger.exception("Notification dispatch failed.")
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass
    finally:
        await dispose_engine()
        logger.info("Notification worker stopped.")


if __name__ == "__main__":
    asyncio.run(main())
