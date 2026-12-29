"""Standalone periodic report worker: scheduled reports.

Run from backend/:

    .venv/Scripts/python -m app.workers.report_worker

Every `REPORT_SCAN_SECONDS` (default 60 s) the worker runs active scheduled
reports whose `next_run_at` is due, stores an export file and advances the
schedule. Requires the `app_list_due_report_schedules()` database function.
"""

from __future__ import annotations

import asyncio
import logging
import time
import signal
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.core.config import get_settings
from app.core.db import apply_db_context, dispose_engine, get_session_factory
from app.models.reports import ReportExport, ReportSchedule
from app.services import report_export_service

logger = logging.getLogger(__name__)


def _advance(now: datetime, frequency: str) -> datetime:
    if frequency == "weekly":
        return now + timedelta(days=7)
    if frequency == "monthly":
        return now + timedelta(days=30)
    return now + timedelta(days=1)


async def _run_due() -> int:
    factory = get_session_factory()
    async with factory() as lookup:
        rows = await lookup.execute(text("SELECT schedule_id, tenant_id FROM app_list_due_report_schedules()"))
        due = rows.all()

    ran = 0
    for schedule_id, tenant_id in due:
        async with factory() as session:
            try:
                await apply_db_context(session, tenant_id=tenant_id)
                schedule = await session.get(ReportSchedule, schedule_id)
                if schedule is None or not schedule.is_active:
                    await session.rollback()
                    continue
                now = datetime.now(timezone.utc)
                if schedule.next_run_at > now:
                    await session.rollback()
                    continue

                parameters = schedule.parameters or {}
                export = ReportExport(
                    tenant_id=tenant_id,
                    requested_by=None,
                    report_type=schedule.report_type,
                    format=schedule.format,
                    parameters=parameters,
                    status="failed",
                )
                session.add(export)
                await session.flush()
                await report_export_service.generate_export(session, export)

                schedule.last_run_at = now
                schedule.next_run_at = _advance(now, schedule.frequency)
                schedule.updated_at = now
                await session.commit()
                ran += 1
            except Exception:
                await session.rollback()
                logger.exception("Scheduled report %s failed", schedule_id)
    return ran



async def _all_export_tenant_ids(engine=None) -> list[uuid.UUID]:
    owns_engine = engine is None
    if owns_engine:
        settings = get_settings()
        owner_url = settings.database_url_migrations.replace(
            "postgresql+psycopg://", "postgresql+asyncpg://", 1
        )
        engine = create_async_engine(owner_url, pool_pre_ping=True)
    try:
        async with engine.connect() as connection:
            rows = await connection.execute(text("SELECT DISTINCT tenant_id FROM report_exports"))
            return [row[0] for row in rows.all()]
    finally:
        if owns_engine:
            await engine.dispose()


async def _cleanup_all_exports(engine=None) -> dict[str, int]:
    totals = {"files_removed": 0, "rows_deleted": 0}
    for tenant_id in await _all_export_tenant_ids(engine):
        async with get_session_factory()() as session:
            try:
                await apply_db_context(session, tenant_id=tenant_id)
                result = await report_export_service.cleanup_expired_exports(
                    session, tenant_id=tenant_id
                )
                await session.commit()
                totals["files_removed"] += result["files_removed"]
                totals["rows_deleted"] += result["rows_deleted"]
            except Exception:
                await session.rollback()
                logger.exception("Export cleanup failed for tenant %s", tenant_id)
    return totals


async def main() -> None:
    settings = get_settings()
    interval = max(1, settings.report_scan_seconds)
    cleanup_interval = max(1, settings.report_cleanup_seconds)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass
    owner_url = settings.database_url_migrations.replace(
        "postgresql+psycopg://", "postgresql+asyncpg://", 1
    )
    owner_engine = create_async_engine(owner_url, pool_pre_ping=True)
    last_cleanup = 0.0
    logger.info("Report worker started; scan every %s s.", interval)
    try:
        while not stop_event.is_set():
            try:
                ran = await _run_due()
                if ran:
                    logger.info("Report worker ran %s schedule(s).", ran)
                if time.monotonic() - last_cleanup >= cleanup_interval:
                    cleaned = await _cleanup_all_exports(owner_engine)
                    last_cleanup = time.monotonic()
                    if cleaned["files_removed"] or cleaned["rows_deleted"]:
                        logger.info(
                            "Export cleanup removed %s file(s) and %s row(s).",
                            cleaned["files_removed"],
                            cleaned["rows_deleted"],
                        )
            except Exception:
                logger.exception("Report scan failed.")
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass
    finally:
        await owner_engine.dispose()
        await dispose_engine()
        logger.info("Report worker stopped.")


if __name__ == "__main__":
    asyncio.run(main())