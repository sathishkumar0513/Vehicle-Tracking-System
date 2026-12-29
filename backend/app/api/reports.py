"""Report routes."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, ensure_tenant, require_permission
from app.core.errors import api_error
from app.core.rate_limit import export_limiter
from app.core.config import get_settings
from app.core.db import apply_db_context, get_db
from app.models.reports import ReportExport, ReportSchedule
from app.schemas.report import (
    DailyMovementRow,
    DeviceHealthRow,
    DistanceRow,
    FleetUtilizationRow,
    GeofenceEventRow,
    IdleRow,
    OfflineVehicleRow,
    OverspeedRow,
    ReportExportCreate,
    ReportExportRead,
    ReportScheduleCreate,
    ReportScheduleRead,
    ReportScheduleUpdate,
    TripReportRow,
)
from app.services import report_export_service, report_service, storage

router = APIRouter(tags=["reports"])


@router.get("/reports/daily", response_model=list[DailyMovementRow])
async def daily_report(
    start_date: date = Query(...),
    end_date: date = Query(...),
    vehicle_id: uuid.UUID | None = Query(default=None),
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> list[DailyMovementRow]:
    tenant_id = ensure_tenant(principal)
    return await report_service.daily_movement(
        session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id
    )


@router.get("/reports/trips", response_model=list[TripReportRow])
async def trips_report(
    start_date: date = Query(...),
    end_date: date = Query(...),
    vehicle_id: uuid.UUID | None = Query(default=None),
    status: str | None = Query(default=None),
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> list[TripReportRow]:
    tenant_id = ensure_tenant(principal)
    return await report_service.trips_report(
        session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id, status=status
    )


@router.get("/reports/distance", response_model=list[DistanceRow])
async def distance_report(
    start_date: date = Query(...),
    end_date: date = Query(...),
    vehicle_id: uuid.UUID | None = Query(default=None),
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> list[DistanceRow]:
    tenant_id = ensure_tenant(principal)
    return await report_service.distance_report(
        session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id
    )


@router.get("/reports/idle", response_model=list[IdleRow])
async def idle_report(
    start_date: date = Query(...),
    end_date: date = Query(...),
    vehicle_id: uuid.UUID | None = Query(default=None),
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> list[IdleRow]:
    tenant_id = ensure_tenant(principal)
    return await report_service.idle_report(
        session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id
    )


@router.get("/reports/overspeed", response_model=list[OverspeedRow])
async def overspeed_report(
    start_date: date = Query(...),
    end_date: date = Query(...),
    vehicle_id: uuid.UUID | None = Query(default=None),
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> list[OverspeedRow]:
    tenant_id = ensure_tenant(principal)
    return await report_service.overspeed_report(
        session, tenant_id=tenant_id, start_date=start_date, end_date=end_date, vehicle_id=vehicle_id
    )


@router.get("/reports/geofence", response_model=list[GeofenceEventRow])
async def geofence_report(
    start_date: date = Query(...),
    end_date: date = Query(...),
    vehicle_id: uuid.UUID | None = Query(default=None),
    geofence_id: uuid.UUID | None = Query(default=None),
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> list[GeofenceEventRow]:
    tenant_id = ensure_tenant(principal)
    return await report_service.geofence_report(
        session,
        tenant_id=tenant_id,
        start_date=start_date,
        end_date=end_date,
        vehicle_id=vehicle_id,
        geofence_id=geofence_id,
    )


@router.get("/reports/offline-vehicles", response_model=list[OfflineVehicleRow])
async def offline_vehicles_report(
    minutes: int = Query(default=30, ge=1, le=10080),
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> list[OfflineVehicleRow]:
    tenant_id = ensure_tenant(principal)
    return await report_service.offline_vehicles_report(session, tenant_id=tenant_id, minutes=minutes)


@router.get("/reports/device-health", response_model=list[DeviceHealthRow])
async def device_health_report(
    device_id: uuid.UUID | None = Query(default=None),
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> list[DeviceHealthRow]:
    tenant_id = ensure_tenant(principal)
    return await report_service.device_health_report(session, tenant_id=tenant_id, device_id=device_id)


@router.get("/reports/fleet-utilization", response_model=FleetUtilizationRow)
async def fleet_utilization_report(
    start_date: date = Query(...),
    end_date: date = Query(...),
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> FleetUtilizationRow:
    tenant_id = ensure_tenant(principal)
    return await report_service.fleet_utilization(
        session, tenant_id=tenant_id, start_date=start_date, end_date=end_date
    )

def _export_to_read(export: ReportExport, *, now: datetime | None = None) -> ReportExportRead:
    now = now or datetime.now(timezone.utc)
    download_url = None
    if (
        export.status == "completed"
        and export.file_path
        and (export.expires_at is None or export.expires_at > now)
    ):
        download_url = f"/api/v1/reports/exports/{export.id}/download"
    return ReportExportRead(
        id=export.id,
        report_type=export.report_type,
        format=export.format,
        status=export.status,
        parameters=export.parameters or {},
        created_at=export.created_at,
        completed_at=export.completed_at,
        expires_at=export.expires_at,
        error=export.error,
        download_url=download_url,
    )


@router.post("/reports/export", response_model=ReportExportRead, status_code=201)
async def create_report_export(
    payload: ReportExportCreate,
    principal: Principal = Depends(require_permission("reports.export")),
    session: AsyncSession = Depends(get_db),
) -> ReportExportRead:
    tenant_id = ensure_tenant(principal)
    settings = get_settings()
    if not export_limiter.allow(str(tenant_id), settings.report_export_rate_limit_per_minute):
        raise api_error(429, "rate_limited", "Too many report export requests.")
    recent_count = await session.scalar(
        select(func.count()).select_from(ReportExport).where(
            ReportExport.tenant_id == tenant_id,
            ReportExport.status == "completed",
            ReportExport.created_at >= datetime.now(timezone.utc) - timedelta(days=1),
        )
    )
    if int(recent_count or 0) >= settings.report_export_quota_per_day:
        raise api_error(429, "export_quota_exceeded", "Report export quota exceeded.")

    parameters: dict = {}
    if payload.start_date is not None:
        parameters["start_date"] = payload.start_date.isoformat()
    if payload.end_date is not None:
        parameters["end_date"] = payload.end_date.isoformat()
    if payload.vehicle_id is not None:
        parameters["vehicle_id"] = str(payload.vehicle_id)
    if payload.geofence_id is not None:
        parameters["geofence_id"] = str(payload.geofence_id)

    export = ReportExport(
        tenant_id=tenant_id,
        requested_by=principal.user_id,
        report_type=payload.report_type,
        format=payload.format,
        parameters=parameters,
        status="failed",
    )
    session.add(export)
    await session.flush()
    export = await report_export_service.generate_export(session, export)
    return _export_to_read(export)


@router.get("/reports/exports", response_model=list[ReportExportRead])
async def list_report_exports(
    limit: int = Query(default=20, ge=1, le=100),
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> list[ReportExportRead]:
    tenant_id = ensure_tenant(principal)
    await report_export_service.cleanup_expired_exports(session, tenant_id=tenant_id)
    rows = (
        await session.scalars(
            select(ReportExport)
            .where(ReportExport.tenant_id == tenant_id)
            .order_by(ReportExport.created_at.desc(), ReportExport.id.desc())
            .limit(limit)
        )
    ).all()
    now = datetime.now(timezone.utc)
    return [_export_to_read(export, now=now) for export in rows]


@router.get("/reports/exports/{export_id}", response_model=ReportExportRead)
async def get_report_export(
    export_id: uuid.UUID,
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> ReportExportRead:
    tenant_id = ensure_tenant(principal)
    export = await session.get(ReportExport, export_id)
    if export is None or export.tenant_id != tenant_id:
        from app.core.errors import api_error

        raise api_error(404, "not_found", "Export not found.")
    return _export_to_read(export)


@router.post("/reports/exports/{export_id}/retry", response_model=ReportExportRead)
async def retry_report_export(
    export_id: uuid.UUID,
    principal: Principal = Depends(require_permission("reports.export")),
    session: AsyncSession = Depends(get_db),
) -> ReportExportRead:
    tenant_id = ensure_tenant(principal)
    export = await session.get(ReportExport, export_id)
    if export is None or export.tenant_id != tenant_id:
        from app.core.errors import api_error

        raise api_error(404, "not_found", "Export not found.")
    if export.status != "failed":
        from app.core.errors import api_error

        raise api_error(409, "export_not_failed", "Only failed exports can be retried.")

    # Remove any partial file from the failed run before starting again.
    if export.file_path:
        report_export_service._remove_export_file(export.file_path)
    export.file_path = None
    export.error = None
    export.completed_at = None
    export.expires_at = None
    await session.flush()
    export = await report_export_service.generate_export(session, export)
    return _export_to_read(export)


@router.get("/reports/exports/{export_id}/download")
async def download_report_export(
    export_id: uuid.UUID,
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
):
    tenant_id = ensure_tenant(principal)
    export = await session.get(ReportExport, export_id)
    if export is None or export.tenant_id != tenant_id or export.status != "completed" or not export.file_path:
        from app.core.errors import api_error

        raise api_error(404, "not_found", "Export not available.")
    if export.expires_at is not None and export.expires_at <= datetime.now(timezone.utc):
        from app.core.errors import api_error

        raise api_error(404, "not_found", "Export has expired.")
    signed_url = storage.signed_download_url(export.file_path, f"{export.report_type}.{export.format}")
    if signed_url:
        return RedirectResponse(url=signed_url, status_code=302)
    path = Path(export.file_path)
    if not storage.export_exists(export.file_path):
        from app.core.errors import api_error

        raise api_error(404, "not_found", "Export file missing.")
    media_type = "application/json" if export.format == "json" else "text/csv"
    return FileResponse(path, media_type=media_type, filename=f"{export.report_type}.{export.format}")


@router.get("/reports/schedules", response_model=list[ReportScheduleRead])
async def list_report_schedules(
    principal: Principal = Depends(require_permission("reports.read")),
    session: AsyncSession = Depends(get_db),
) -> list[ReportScheduleRead]:
    tenant_id = ensure_tenant(principal)
    from sqlalchemy import func, select

    rows = (await session.execute(select(ReportSchedule).where(ReportSchedule.tenant_id == tenant_id).order_by(ReportSchedule.created_at.desc()))).scalars().all()
    return [ReportScheduleRead.model_validate(r, from_attributes=True) for r in rows]


@router.post("/reports/schedules", response_model=ReportScheduleRead, status_code=201)
async def create_report_schedule(
    payload: ReportScheduleCreate,
    principal: Principal = Depends(require_permission("reports.export")),
    session: AsyncSession = Depends(get_db),
) -> ReportScheduleRead:
    tenant_id = ensure_tenant(principal)
    schedule = ReportSchedule(
        tenant_id=tenant_id,
        name=payload.name,
        report_type=payload.report_type,
        parameters=payload.parameters,
        format=payload.format,
        frequency=payload.frequency,
        timezone=payload.timezone,
        is_active=payload.is_active,
        next_run_at=payload.next_run_at,
        created_by=principal.user_id,
    )
    session.add(schedule)
    await session.flush()
    if schedule.created_at is None:
        schedule.created_at = datetime.now(timezone.utc)
    if schedule.updated_at is None:
        schedule.updated_at = datetime.now(timezone.utc)
    await session.commit()
    return ReportScheduleRead.model_validate(schedule, from_attributes=True)


@router.patch("/reports/schedules/{schedule_id}", response_model=ReportScheduleRead)
async def update_report_schedule(
    schedule_id: uuid.UUID,
    payload: ReportScheduleUpdate,
    principal: Principal = Depends(require_permission("reports.export")),
    session: AsyncSession = Depends(get_db),
) -> ReportScheduleRead:
    tenant_id = ensure_tenant(principal)
    from sqlalchemy import func, select

    schedule = (await session.execute(select(ReportSchedule).where(ReportSchedule.id == schedule_id, ReportSchedule.tenant_id == tenant_id))).scalar_one_or_none()
    if schedule is None:
        from app.core.errors import api_error

        raise api_error(404, "not_found", "Schedule not found.")
    if payload.name is not None:
        schedule.name = payload.name
    if payload.report_type is not None:
        schedule.report_type = payload.report_type
    if payload.format is not None:
        schedule.format = payload.format
    if payload.frequency is not None:
        schedule.frequency = payload.frequency
    if payload.parameters is not None:
        schedule.parameters = payload.parameters
    if payload.timezone is not None:
        schedule.timezone = payload.timezone
    if payload.is_active is not None:
        schedule.is_active = payload.is_active
    if payload.next_run_at is not None:
        schedule.next_run_at = payload.next_run_at
    schedule.updated_at = datetime.now(timezone.utc)
    await session.commit()
    return ReportScheduleRead.model_validate(schedule, from_attributes=True)


@router.delete("/reports/schedules/{schedule_id}", status_code=204)
async def delete_report_schedule(
    schedule_id: uuid.UUID,
    principal: Principal = Depends(require_permission("reports.export")),
    session: AsyncSession = Depends(get_db),
) -> None:
    tenant_id = ensure_tenant(principal)
    from sqlalchemy import func, select

    schedule = (await session.execute(select(ReportSchedule).where(ReportSchedule.id == schedule_id, ReportSchedule.tenant_id == tenant_id))).scalar_one_or_none()
    if schedule is None:
        from app.core.errors import api_error

        raise api_error(404, "not_found", "Schedule not found.")
    await session.delete(schedule)
    await session.commit()
