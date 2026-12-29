"""Vehicle routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    Principal,
    ensure_tenant,
    get_meta,
    require_permission,
)
from app.core.db import get_db
from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.schemas.common import Page
from app.schemas.vehicle import (
    VEHICLE_STATUSES,
    VehicleCategoryRead,
    VehicleCreate,
    VehicleRead,
    VehicleUpdate,
)
from app.services import vehicle_service

router = APIRouter(tags=["vehicles"])


@router.get("/vehicle-categories", response_model=list[VehicleCategoryRead])
async def list_vehicle_categories(
    principal: Principal = Depends(require_permission("vehicles.read")),
    session: AsyncSession = Depends(get_db),
) -> list[VehicleCategoryRead]:
    return await vehicle_service.list_categories(session)  # type: ignore[return-value]


@router.get("/vehicles", response_model=Page[VehicleRead])
async def list_vehicles(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    search: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None, max_length=30),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    principal: Principal = Depends(require_permission("vehicles.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[VehicleRead]:
    tenant_id = ensure_tenant(principal)
    status_value: str | None = None
    if status_filter is not None:
        status_value = status_filter.strip().lower()
        if status_value not in VEHICLE_STATUSES:
            raise api_error(
                400,
                "invalid_status",
                f"Status must be one of: {', '.join(VEHICLE_STATUSES)}.",
            )
    return await vehicle_service.list_vehicles(
        session,
        tenant_id=tenant_id,
        page=page,
        page_size=page_size,
        search=search,
        category=category,
        status=status_value,
    )


@router.post("/vehicles", response_model=VehicleRead, status_code=status.HTTP_201_CREATED)
async def create_vehicle(
    payload: VehicleCreate,
    principal: Principal = Depends(require_permission("vehicles.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> VehicleRead:
    tenant_id = ensure_tenant(principal)
    return await vehicle_service.create_vehicle(
        session,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.get("/vehicles/{vehicle_id}", response_model=VehicleRead)
async def get_vehicle(
    vehicle_id: uuid.UUID,
    principal: Principal = Depends(require_permission("vehicles.read")),
    session: AsyncSession = Depends(get_db),
) -> VehicleRead:
    tenant_id = ensure_tenant(principal)
    return await vehicle_service.get_vehicle(session, vehicle_id, tenant_id=tenant_id)


@router.patch("/vehicles/{vehicle_id}", response_model=VehicleRead)
async def update_vehicle(
    vehicle_id: uuid.UUID,
    payload: VehicleUpdate,
    principal: Principal = Depends(require_permission("vehicles.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> VehicleRead:
    tenant_id = ensure_tenant(principal)
    return await vehicle_service.update_vehicle(
        session,
        vehicle_id,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.delete("/vehicles/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_vehicle(
    vehicle_id: uuid.UUID,
    principal: Principal = Depends(require_permission("vehicles.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> Response:
    tenant_id = ensure_tenant(principal)
    await vehicle_service.archive_vehicle(
        session,
        vehicle_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
