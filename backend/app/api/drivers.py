"""Driver routes."""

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
from app.schemas.driver import (
    DRIVER_STATUSES,
    DriverAssignRequest,
    DriverCreate,
    DriverRead,
    DriverUpdate,
)
from app.services import driver_service

router = APIRouter(tags=["drivers"])


@router.get("/drivers", response_model=Page[DriverRead])
async def list_drivers(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    search: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    principal: Principal = Depends(require_permission("drivers.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[DriverRead]:
    tenant_id = ensure_tenant(principal)
    status_value: str | None = None
    if status_filter is not None:
        status_value = status_filter.strip().lower()
        if status_value not in DRIVER_STATUSES:
            raise api_error(400, "invalid_status", f"Status must be one of: {', '.join(DRIVER_STATUSES)}.")
    return await driver_service.list_drivers(
        session,
        tenant_id=tenant_id,
        page=page,
        page_size=page_size,
        search=search,
        status=status_value,
    )


@router.post("/drivers", response_model=DriverRead, status_code=status.HTTP_201_CREATED)
async def create_driver(
    payload: DriverCreate,
    principal: Principal = Depends(require_permission("drivers.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> DriverRead:
    tenant_id = ensure_tenant(principal)
    return await driver_service.create_driver(
        session,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.get("/drivers/{driver_id}", response_model=DriverRead)
async def get_driver(
    driver_id: uuid.UUID,
    principal: Principal = Depends(require_permission("drivers.read")),
    session: AsyncSession = Depends(get_db),
) -> DriverRead:
    tenant_id = ensure_tenant(principal)
    return await driver_service.get_driver(session, tenant_id=tenant_id, driver_id=driver_id)


@router.patch("/drivers/{driver_id}", response_model=DriverRead)
async def update_driver(
    driver_id: uuid.UUID,
    payload: DriverUpdate,
    principal: Principal = Depends(require_permission("drivers.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> DriverRead:
    tenant_id = ensure_tenant(principal)
    return await driver_service.update_driver(
        session,
        driver_id,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.post("/drivers/{driver_id}/assign", response_model=DriverRead)
async def assign_driver(
    driver_id: uuid.UUID,
    payload: DriverAssignRequest,
    principal: Principal = Depends(require_permission("drivers.assign")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> DriverRead:
    tenant_id = ensure_tenant(principal)
    return await driver_service.assign_driver(
        session,
        driver_id,
        payload.vehicle_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.post("/drivers/{driver_id}/unassign", status_code=status.HTTP_204_NO_CONTENT)
async def unassign_driver(
    driver_id: uuid.UUID,
    principal: Principal = Depends(require_permission("drivers.assign")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> Response:
    tenant_id = ensure_tenant(principal)
    await driver_service.unassign_driver(
        session,
        driver_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/drivers/{driver_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_driver(
    driver_id: uuid.UUID,
    principal: Principal = Depends(require_permission("drivers.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> Response:
    tenant_id = ensure_tenant(principal)
    await driver_service.archive_driver(
        session,
        driver_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)