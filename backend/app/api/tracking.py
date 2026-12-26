"""Tracking read routes: current positions, history and simplified route."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, ensure_tenant, require_permission
from app.core.db import get_db
from app.schemas.common import Page
from app.schemas.trip import TripRead
from app.schemas.tracking import CurrentPositionRead, PositionRead, RouteRead
from app.services import tracking_service, trip_service

router = APIRouter(prefix="/tracking", tags=["tracking"])


@router.get("/current", response_model=list[CurrentPositionRead])
async def list_current_positions(
    vehicle_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    principal: Principal = Depends(require_permission("tracking.read")),
    session: AsyncSession = Depends(get_db),
) -> list[CurrentPositionRead]:
    tenant_id = ensure_tenant(principal)
    return await tracking_service.list_current(
        session,
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        status=status_filter,
    )


@router.get("/positions", response_model=Page[PositionRead])
async def list_position_history(
    vehicle_id: uuid.UUID | None = Query(default=None),
    device_id: uuid.UUID | None = Query(default=None),
    from_time: datetime = Query(alias="from"),
    to_time: datetime = Query(alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=100, ge=1, le=500),
    principal: Principal = Depends(require_permission("tracking.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[PositionRead]:
    tenant_id = ensure_tenant(principal)
    return await tracking_service.list_history(
        session,
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        device_id=device_id,
        from_time=from_time,
        to_time=to_time,
        page=page,
        page_size=page_size,
    )


@router.get("/route", response_model=RouteRead)
async def get_vehicle_route(
    vehicle_id: uuid.UUID = Query(...),
    from_time: datetime = Query(alias="from"),
    to_time: datetime = Query(alias="to"),
    principal: Principal = Depends(require_permission("tracking.read")),
    session: AsyncSession = Depends(get_db),
) -> RouteRead:
    tenant_id = ensure_tenant(principal)
    return await tracking_service.get_route(
        session,
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        from_time=from_time,
        to_time=to_time,
    )


@router.get("/trips", response_model=Page[TripRead])
async def list_vehicle_trips(
    vehicle_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    from_time: datetime | None = Query(default=None, alias="from"),
    to_time: datetime | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: Principal = Depends(require_permission("trips.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[TripRead]:
    """Alias of GET /trips, kept for the agreed tracking contract."""
    tenant_id = ensure_tenant(principal)
    return await trip_service.list_trips(
        session,
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        status=status_filter,
        from_time=from_time,
        to_time=to_time,
        page=page,
        page_size=page_size,
    )
