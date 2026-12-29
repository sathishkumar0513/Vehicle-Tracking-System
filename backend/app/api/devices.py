"""GPS device routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    Principal,
    ensure_tenant,
    get_meta,
    get_traccar_client_dep,
    require_permission,
)
from app.core.db import get_db
from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.integrations.traccar.traccar_client import TraccarClient
from app.schemas.common import Page
from app.schemas.device import (
    DEVICE_STATUSES,
    DeviceAssignRequest,
    DeviceAssignmentRead,
    DeviceCreate,
    DeviceHealthResponse,
    DeviceRead,
    DeviceUpdate,
)
from app.services import device_service

router = APIRouter(prefix="/devices", tags=["devices"])


@router.get("", response_model=Page[DeviceRead])
async def list_devices(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    search: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    principal: Principal = Depends(require_permission("devices.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[DeviceRead]:
    tenant_id = ensure_tenant(principal)
    status_value: str | None = None
    if status_filter is not None:
        status_value = status_filter.strip().lower()
        if status_value not in DEVICE_STATUSES:
            raise api_error(
                400,
                "invalid_status",
                f"Status must be one of: {', '.join(DEVICE_STATUSES)}.",
            )
    return await device_service.list_devices(
        session,
        tenant_id=tenant_id,
        page=page,
        page_size=page_size,
        search=search,
        status=status_value,
    )


@router.post("", response_model=DeviceRead, status_code=status.HTTP_201_CREATED)
async def register_device(
    payload: DeviceCreate,
    principal: Principal = Depends(require_permission("devices.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
    traccar_client: TraccarClient | None = Depends(get_traccar_client_dep),
) -> DeviceRead:
    tenant_id = ensure_tenant(principal)
    return await device_service.register_device(
        session,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
        traccar_client=traccar_client,
    )


@router.post("/{device_id}/sync", response_model=DeviceRead)
async def sync_device(
    device_id: uuid.UUID,
    principal: Principal = Depends(require_permission("devices.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
    traccar_client: TraccarClient | None = Depends(get_traccar_client_dep),
) -> DeviceRead:
    tenant_id = ensure_tenant(principal)
    return await device_service.sync_device_to_traccar(
        session,
        device_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
        traccar_client=traccar_client,
    )


@router.get("/{device_id}", response_model=DeviceRead)
async def get_device(
    device_id: uuid.UUID,
    principal: Principal = Depends(require_permission("devices.read")),
    session: AsyncSession = Depends(get_db),
) -> DeviceRead:
    tenant_id = ensure_tenant(principal)
    return await device_service.get_device(session, device_id, tenant_id=tenant_id)


@router.patch("/{device_id}", response_model=DeviceRead)
async def update_device(
    device_id: uuid.UUID,
    payload: DeviceUpdate,
    principal: Principal = Depends(require_permission("devices.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> DeviceRead:
    tenant_id = ensure_tenant(principal)
    return await device_service.update_device(
        session,
        device_id,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.post("/{device_id}/assign", response_model=DeviceRead)
async def assign_device(
    device_id: uuid.UUID,
    payload: DeviceAssignRequest,
    principal: Principal = Depends(require_permission("devices.assign")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> DeviceRead:
    tenant_id = ensure_tenant(principal)
    return await device_service.assign_device(
        session,
        device_id,
        payload.vehicle_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.post("/{device_id}/unassign", status_code=status.HTTP_204_NO_CONTENT)
async def unassign_device(
    device_id: uuid.UUID,
    principal: Principal = Depends(require_permission("devices.assign")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> Response:
    tenant_id = ensure_tenant(principal)
    await device_service.unassign_device(
        session,
        device_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{device_id}/assignments", response_model=list[DeviceAssignmentRead])
async def list_device_assignments(
    device_id: uuid.UUID,
    principal: Principal = Depends(require_permission("devices.read")),
    session: AsyncSession = Depends(get_db),
) -> list[DeviceAssignmentRead]:
    tenant_id = ensure_tenant(principal)
    return await device_service.list_assignments(session, device_id, tenant_id=tenant_id)


@router.get("/{device_id}/health", response_model=DeviceHealthResponse)
async def get_device_health(
    device_id: uuid.UUID,
    principal: Principal = Depends(require_permission("devices.read")),
    session: AsyncSession = Depends(get_db),
) -> DeviceHealthResponse:
    tenant_id = ensure_tenant(principal)
    return await device_service.get_health(session, device_id, tenant_id=tenant_id)
