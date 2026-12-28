"""Standalone periodic alert worker: offline and unusual stoppage rules.

Run from backend/:

    .venv/Scripts/python -m app.workers.alert_worker

Every `ALERT_OFFLINE_SCAN_SECONDS` (default 60 s) the worker evaluates active
offline and unusual stoppage rules for active companies under tenant RLS and
creates alerts. Offline evaluation also marks stale `current_positions.status`
as `offline`. Overspeed, ignition and power alerts are created by the
ingestion path and do not need this worker.
"""

from __future__ import annotations

import asyncio
import logging
import signal

from app.core.config import get_settings
from app.core.db import dispose_engine
from app.services.alert_evaluation import (
    evaluate_offline_alerts,
    evaluate_stoppage_alerts,
)

logger = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    interval = max(1, settings.alert_offline_scan_seconds)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass  # Windows event loop does not support signal handlers.

    logger.info("Alert worker started; offline and stoppage scan every %s s.", interval)
    try:
        while not stop_event.is_set():
            try:
                created = await evaluate_offline_alerts()
                if created:
                    logger.info("Offline alert scan created %s alert(s).", created)
            except Exception:
                logger.exception("Offline alert scan failed.")
            try:
                created = await evaluate_stoppage_alerts()
                if created:
                    logger.info("Stoppage alert scan created %s alert(s).", created)
            except Exception:
                logger.exception("Stoppage alert scan failed.")
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass
    finally:
        await dispose_engine()
        logger.info("Alert worker stopped.")


if __name__ == "__main__":
    asyncio.run(main())
