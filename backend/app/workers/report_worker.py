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
import signal
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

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
                    status="running",
                )
                session.add(export)
                await session.flush()

                try:
                    rows_data = await report_export_service.generate_rows(
                        session, tenant_id=tenant_id, report_type=schedule.report_type, parameters=parameters
                    )
                    if schedule.format == "json":
                        content = report_export_service.render_json(rows_data)
                        ext = "json"
                    else:
                        content = report_export_service.render_csv(rows_data)
                        ext = "csv"
                    from pathlib import Path

                    export_dir = Path("exports") / str(tenant_id)
                    export_dir.mkdir(parents=True, exist_ok=True)
                    file_path = export_dir / f"{export.id}.{ext}"
                    file_path.write_text(content, encoding="utf-8")
                    export.file_path = str(file_path)
                    export.status = "completed"
                    export.completed_at = now
                    export.expires_at = now + timedelta(days=1)
                except Exception as exc:
                    export.status = "failed"
                    export.error = str(exc)
                    export.completed_at = now

                schedule.last_run_at = now
                schedule.next_run_at = _advance(now, schedule.frequency)
                schedule.updated_at = now
                await session.commit()
                ran += 1
            except Exception:
                await session.rollback()
                logger.exception("Scheduled report %s failed", schedule_id)
    return ran


async def main() -> None:
    settings = get_settings()
    interval = max(1, getattr(settings, "report_scan_seconds", 60))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    stop_event = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop_event.set)
        except (NotImplementedError, RuntimeError):
            pass
    logger.info("Report worker started; scan every %s s.", interval)
    try:
        while not stop_event.is_set():
            try:
                ran = await _run_due()
                if ran:
                    logger.info("Report worker ran %s schedule(s).", ran)
            except Exception:
                logger.exception("Report scan failed.")
            try:
                await asyncio.wait_for(stop_event.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass
    finally:
        await dispose_engine()
        logger.info("Report worker stopped.")


if __name__ == "__main__":
    asyncio.run(main())
PY
echo done