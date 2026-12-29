"""Report export generation services."""

from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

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

    if report_type == "daily":
        if start_date is None or end_date is None:
            raise ValueError("start_date and end_date are required")
        rows = await report_service.daily_movement(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id)
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "trips":
        if start_date is None or end_date is None:
            raise ValueError("start_date and end_date are required")
        rows = await report_service.trips_report(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id, status=parameters.get("status"))
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "distance":
        if start_date is None or end_date is None:
            raise ValueError("start_date and end_date are required")
        rows = await report_service.distance_report(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id)
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "idle":
        if start_date is None or end_date is None:
            raise ValueError("start_date and end_date are required")
        rows = await report_service.idle_report(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id)
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "overspeed":
        if start_date is None or end_date is None:
            raise ValueError("start_date and end_date are required")
        rows = await report_service.overspeed_report(session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id)
        return [r.model_dump(mode="json") for r in rows]
    if report_type == "geofence":
        if start_date is None or end_date is None:
            raise ValueError("start_date and end_date are required")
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
        if start_date is None or end_date is None:
            raise ValueError("start_date and end_date are required")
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
