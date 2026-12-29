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
                    file_path = report_export_service.export_file_path(
                        tenant_id, export.id, ext
                    )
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


async def _cleanup_exports() -> dict[str, int]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    retention_days = max(1, getattr(settings, "report_export_retention_days", 7))
    row_cutoff = now - timedelta(days=retention_days)
    factory = get_session_factory()
    async with factory() as lookup:
        rows = await lookup.execute(
            text(
                "SELECT tenant_id FROM app_list_report_export_cleanup_tenants("
                ":expired_before, :created_before)"
            ),
            {"expired_before": now, "created_before": row_cutoff},
        )
        tenant_ids = [row[0] for row in rows.all()]

    totals = {"files_removed": 0, "rows_deleted": 0}
    for tenant_id in tenant_ids:
        async with factory() as session:
            try:
                await apply_db_context(session, tenant_id=tenant_id)
                result = await report_export_service.cleanup_exports(
                    session,
                    tenant_id=tenant_id,
                    now=now,
                    retention_days=retention_days,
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
                cleaned = await _cleanup_exports()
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
        await dispose_engine()
        logger.info("Report worker stopped.")


if __name__ == "__main__":
    asyncio.run(main())