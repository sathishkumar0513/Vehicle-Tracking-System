"""Report routes."""

from __future__ import annotations

import uuid
from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, ensure_tenant, require_permission
from app.core.db import get_db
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