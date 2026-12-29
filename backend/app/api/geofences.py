"""Geofence routes."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, ensure_tenant, require_permission
from app.core.db import get_db
from app.core.errors import api_error
from app.models.fleet import Vehicle
from app.schemas.alert import AlertRead
from app.schemas.common import Page
from app.schemas.geofence import GeofenceCreate, GeofenceRead, GeofenceUpdate
from app.services import alert_service, geofence_service

router = APIRouter(tags=["geofences"])


@router.get("/geofences", response_model=Page[GeofenceRead])
async def list_geofences(
    vehicle_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: Principal = Depends(require_permission("geofences.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[GeofenceRead]:
    tenant_id = ensure_tenant(principal)
    items = await geofence_service.list_geofences(session, tenant_id=tenant_id, vehicle_id=vehicle_id)
    start = (page - 1) * page_size
    return Page[GeofenceRead](
        items=[GeofenceRead.model_validate(g) for g in items[start : start + page_size]],
        total=len(items),
        page=page,
        page_size=page_size,
    )


@router.get("/geofences/events", response_model=Page[AlertRead])
async def list_geofence_events(
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    vehicle_id: uuid.UUID | None = Query(default=None),
    from_time: datetime | None = Query(default=None, alias="from"),
    to_time: datetime | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: Principal = Depends(require_permission("geofences.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[AlertRead]:
    tenant_id = ensure_tenant(principal)
    return await alert_service.list_alerts(
        session,
        tenant_id=tenant_id,
        status=status_filter,
        alert_type=None,
        alert_types=["geofence_entry", "geofence_exit"],
        vehicle_id=vehicle_id,
        from_time=from_time,
        to_time=to_time,
        page=page,
        page_size=page_size,
    )


async def _ensure_vehicle(session: AsyncSession, tenant_id: uuid.UUID, vehicle_id: uuid.UUID | None) -> None:
    if vehicle_id is None:
        return
    vehicle = await session.get(Vehicle, vehicle_id)
    if vehicle is None or vehicle.tenant_id != tenant_id or vehicle.deleted_at is not None:
        raise api_error(404, "not_found", "Vehicle not found.")


@router.post("/geofences", response_model=GeofenceRead, status_code=status.HTTP_201_CREATED)
async def create_geofence(
    payload: GeofenceCreate,
    principal: Principal = Depends(require_permission("geofences.manage")),
    session: AsyncSession = Depends(get_db),
) -> GeofenceRead:
    tenant_id = ensure_tenant(principal)
    await _ensure_vehicle(session, tenant_id=tenant_id, vehicle_id=payload.vehicle_id)
    geofence = await geofence_service.create_geofence(
        session, tenant_id=tenant_id, payload=payload, created_by=principal.user_id
    )
    await session.refresh(geofence)
    await session.commit()
    return GeofenceRead.model_validate(geofence)


@router.get("/geofences/{geofence_id}", response_model=GeofenceRead)
async def get_geofence(
    geofence_id: uuid.UUID,
    principal: Principal = Depends(require_permission("geofences.read")),
    session: AsyncSession = Depends(get_db),
) -> GeofenceRead:
    tenant_id = ensure_tenant(principal)
    geofence = await geofence_service.get_geofence(session, tenant_id=tenant_id, geofence_id=geofence_id)
    if geofence is None:
        raise api_error(404, "not_found", "Geofence not found.")
    return GeofenceRead.model_validate(geofence)


@router.patch("/geofences/{geofence_id}", response_model=GeofenceRead)
async def update_geofence(
    geofence_id: uuid.UUID,
    payload: GeofenceUpdate,
    principal: Principal = Depends(require_permission("geofences.manage")),
    session: AsyncSession = Depends(get_db),
) -> GeofenceRead:
    tenant_id = ensure_tenant(principal)
    geofence = await geofence_service.get_geofence(session, tenant_id=tenant_id, geofence_id=geofence_id)
    if geofence is None:
        raise api_error(404, "not_found", "Geofence not found.")
    await _ensure_vehicle(session, tenant_id=tenant_id, vehicle_id=payload.vehicle_id)
    await geofence_service.update_geofence(session, geofence=geofence, payload=payload)
    await session.commit()
    return GeofenceRead.model_validate(geofence)


@router.delete("/geofences/{geofence_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_geofence(
    geofence_id: uuid.UUID,
    principal: Principal = Depends(require_permission("geofences.manage")),
    session: AsyncSession = Depends(get_db),
) -> Response:
    tenant_id = ensure_tenant(principal)
    geofence = await geofence_service.get_geofence(
        session, tenant_id=tenant_id, geofence_id=geofence_id, for_update=True
    )
    if geofence is None:
        raise api_error(404, "not_found", "Geofence not found.")
    await geofence_service.delete_geofence(session, geofence=geofence)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
