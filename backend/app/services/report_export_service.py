"""Report export generation services."""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import apply_db_context, get_session_factory
from app.models.reports import ReportExport

from app.schemas.report import (
    DailyMovementRow,
    DeviceHealthRow,
    DistanceRow,
    FleetUtilizationRow,
    IdleRow,
    OfflineVehicleRow,
    OverspeedRow,
    TripReportRow,
)
from app.services import report_service

EXPORT_DIR = Path("exports")

REPORT_TYPES = {
    "daily": "daily_movement",
    "trips": "trips_report",
    "distance": "distance_report",
    "idle": "idle_report",
    "overspeed": "overspeed_report",
    "geofence": "geofence_report",
    "offline-vehicles": "offline_vehicles_report",
    "device-health": "device_health_report",
    "fleet-utilization": "fleet_utilization",
}


def _parse_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _parse_uuid(value: Any) -> uuid.UUID | None:
    if value is None:
        return None
    if isinstance(value, uuid.UUID):
        return value
    return uuid.UUID(str(value))


async def generate_rows(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    report_type: str,
    parameters: dict[str, Any],
) -> list[dict[str, Any]]:
    start_date = _parse_date(parameters.get("start_date"))
    end_date = _parse_date(parameters.get("end_date"))
    vehicle_id = _parse_uuid(parameters.get("vehicle_id"))
    device_id = _parse_uuid(parameters.get("device_id"))
    minutes = parameters.get("minutes", 30)

    if report_type in {
        "daily", "trips", "distance", "idle", "overspeed", "geofence", "fleet-utilization"
    } and (start_date is None or end_date is None):
        raise ValueError("start_date and end_date are required")

    if report_type == "daily":
        rows = await report_service.daily_movement(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id)
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "trips":
        rows = await report_service.trips_report(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id, status=parameters.get("status"))
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "distance":
        rows = await report_service.distance_report(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id)
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "idle":
        rows = await report_service.idle_report(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id)
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "overspeed":
        rows = await report_service.overspeed_report(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id)
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "geofence":
        geofence_id = _parse_uuid(parameters.get("geofence_id"))
        rows = await report_service.geofence_report(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id, geofence_id=geofence_id)
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "offline-vehicles":
        rows = await report_service.offline_vehicles_report(session, tenant_id=tenant_id, minutes=int(minutes))
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "device-health":
        rows = await report_service.device_health_report(session, tenant_id=tenant_id, device_id=device_id)
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "fleet-utilization":
        row = await report_service.fleet_utilization(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date)
        return [row.model_dump(mode="json")]
    raise ValueError(f"unknown report_type: {report_type}")


def render_csv(rows: list[dict[str, Any]]) -> str:
    if not rows:
        return ""
    fieldnames = list(rows[0].keys())
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames)
    writer.writeheader()
    for row in rows:
        writer.writerow({key: ("" if value is None else value) for key, value in row.items()})
    return buffer.getvalue()


def render_json(rows: list[dict[str, Any]]) -> str:
    return json.dumps(rows, default=str, indent=2)


def export_file_path(tenant_id: uuid.UUID, export_id: uuid.UUID, fmt: str) -> Path:
    tenant_dir = EXPORT_DIR / str(tenant_id)
    tenant_dir.mkdir(parents=True, exist_ok=True)
    return tenant_dir / f"{export_id}.{fmt}"


def _remove_export_file(file_path: str | None) -> bool:
    if not file_path:
        return False
    path = Path(file_path).resolve()
    try:
        path.relative_to(EXPORT_DIR.resolve())
    except ValueError:
        return False
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


async def cleanup_expired_exports(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
) -> dict[str, int]:
    """Remove expired export files on demand and delete very old export rows."""
    now = datetime.now(timezone.utc)
    retention_days = max(1, get_settings().report_export_retention_days)
    row_cutoff = now - timedelta(days=retention_days)
    exports = (
        await session.scalars(
            select(ReportExport).where(
                ReportExport.tenant_id == tenant_id,
                or_(
                    (
                        ReportExport.file_path.is_not(None)
                        & ReportExport.expires_at.is_not(None)
                        & (ReportExport.expires_at <= now)
                    ),
                    ReportExport.created_at < row_cutoff,
                ),
            )
        )
    ).all()
    files_removed = 0
    for export in exports:
        if _remove_export_file(export.file_path):
            files_removed += 1
        if export.created_at >= row_cutoff and export.file_path is not None:
            export.file_path = None
    await session.flush()

    deleted = await session.execute(
        delete(ReportExport).where(
            ReportExport.tenant_id == tenant_id,
            ReportExport.created_at < row_cutoff,
        )
    )
    await session.flush()
    return {"files_removed": files_removed, "rows_deleted": deleted.rowcount or 0}


async def run_export(export_id: uuid.UUID, tenant_id: uuid.UUID) -> None:
    """Generate one queued export in the background and update its status."""
    factory = get_session_factory()
    try:
        async with factory() as session:
            await apply_db_context(session, tenant_id=tenant_id)
            export = await session.get(ReportExport, export_id)
            if export is None or export.tenant_id != tenant_id or export.status != "queued":
                await session.rollback()
                return

            export.status = "running"
            export.error = None
            await session.commit()

            await apply_db_context(session, tenant_id=tenant_id)

            try:
                rows = await generate_rows(
                    session, tenant_id=tenant_id, report_type=export.report_type, parameters=export.parameters or {}
                )
                if export.format == "json":
                    content = render_json(rows)
                    ext = "json"
                else:
                    content = render_csv(rows)
                    ext = "csv"
                file_path = export_file_path(tenant_id, export.id, ext)
                file_path.write_text(content, encoding="utf-8")
                now = datetime.now(timezone.utc)
                export.file_path = str(file_path)
                export.status = "completed"
                export.completed_at = now
                export.expires_at = now + timedelta(days=1)
                export.error = None
            except Exception as exc:  # Keep the failure reason for the user.
                now = datetime.now(timezone.utc)
                export.status = "failed"
                export.completed_at = now
                export.error = f"Export failed: {exc}"
            await apply_db_context(session, tenant_id=tenant_id)
            await session.commit()
    except Exception as exc:
        # Never let a background task crash the request or leave a 500.
        try:
            async with factory() as session:
                await apply_db_context(session, tenant_id=tenant_id)
                export = await session.get(ReportExport, export_id)
                if export is not None and export.tenant_id == tenant_id:
                    export.status = "failed"
                    export.completed_at = datetime.now(timezone.utc)
                    export.error = f"Export failed: {exc}"
                    await session.commit()
        except Exception:
            pass
        return
