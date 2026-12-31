"""Trip routes: list, detail, manual trip creation and assignment."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, ensure_tenant, get_meta, require_permission
from app.core.db import get_db
from app.core.request_meta import RequestMeta
from app.schemas.common import Page
from app.schemas.trip import TripAssignRequest, TripCreate, TripDetailRead, TripRead
from app.services import trip_service

router = APIRouter(prefix="/trips", tags=["trips"])


@router.get("", response_model=Page[TripRead])
async def list_trips(
    vehicle_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    from_time: datetime | None = Query(default=None, alias="from"),
    to_time: datetime | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: Principal = Depends(require_permission("trips.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[TripRead]:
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


@router.post("", response_model=TripRead, status_code=status.HTTP_201_CREATED)
async def create_trip(
    payload: TripCreate,
    principal: Principal = Depends(require_permission("trips.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> TripRead:
    tenant_id = ensure_tenant(principal)
    return await trip_service.create_manual_trip(
        session,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.post("/{trip_id}/assign", response_model=TripRead)
async def assign_trip(
    trip_id: uuid.UUID,
    payload: TripAssignRequest,
    principal: Principal = Depends(require_permission("trips.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> TripRead:
    tenant_id = ensure_tenant(principal)
    return await trip_service.assign_trip(
        session,
        trip_id,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.get("/{trip_id}", response_model=TripDetailRead)
async def get_trip(
    trip_id: uuid.UUID,
    principal: Principal = Depends(require_permission("trips.read")),
    session: AsyncSession = Depends(get_db),
) -> TripDetailRead:
    tenant_id = ensure_tenant(principal)
    return await trip_service.get_trip_detail(session, trip_id=trip_id, tenant_id=tenant_id)
