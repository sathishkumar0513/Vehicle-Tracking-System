"""Vehicle CCTV routes: cameras, live streams and recordings."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    Principal,
    ensure_tenant,
    get_meta,
    require_permission,
)
from app.core.db import apply_db_context, get_db
from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.schemas.cctv import (
    CAMERA_STATUSES,
    RECORDING_STATUSES,
    CameraCreate,
    CameraLiveRead,
    CameraRead,
    CameraUpdate,
    RecordingCreate,
    RecordingPlaybackRead,
    RecordingRead,
)
from app.repositories import cctv as cctv_repo
from app.repositories import identity as identity_repo
from app.schemas.common import Page
from app.services import cctv_relay, cctv_service

router = APIRouter(prefix="/cctv", tags=["cctv"])


def _live_link_invalid():
    return api_error(
        403, "live_link_invalid", "The live stream link is invalid or expired."
    )


@router.get("/cameras", response_model=Page[CameraRead])
async def list_cameras(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    search: str | None = Query(default=None, max_length=100),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    vehicle_id: uuid.UUID | None = Query(default=None),
    principal: Principal = Depends(require_permission("cctv.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[CameraRead]:
    tenant_id = ensure_tenant(principal)
    status_value: str | None = None
    if status_filter is not None:
        status_value = status_filter.strip().lower()
        if status_value not in CAMERA_STATUSES:
            raise api_error(
                400,
                "invalid_status",
                f"Status must be one of: {', '.join(CAMERA_STATUSES)}.",
            )
    return await cctv_service.list_cameras(
        session,
        tenant_id=tenant_id,
        page=page,
        page_size=page_size,
        search=search,
        status=status_value,
        vehicle_id=vehicle_id,
    )


@router.post("/cameras", response_model=CameraRead, status_code=status.HTTP_201_CREATED)
async def create_camera(
    payload: CameraCreate,
    principal: Principal = Depends(require_permission("cctv.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> CameraRead:
    tenant_id = ensure_tenant(principal)
    return await cctv_service.create_camera(
        session,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.get("/cameras/{camera_id}", response_model=CameraRead)
async def get_camera(
    camera_id: uuid.UUID,
    principal: Principal = Depends(require_permission("cctv.read")),
    session: AsyncSession = Depends(get_db),
) -> CameraRead:
    tenant_id = ensure_tenant(principal)
    return await cctv_service.get_camera(session, camera_id, tenant_id=tenant_id)


@router.patch("/cameras/{camera_id}", response_model=CameraRead)
async def update_camera(
    camera_id: uuid.UUID,
    payload: CameraUpdate,
    principal: Principal = Depends(require_permission("cctv.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> CameraRead:
    tenant_id = ensure_tenant(principal)
    return await cctv_service.update_camera(
        session,
        camera_id,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.delete("/cameras/{camera_id}", status_code=status.HTTP_204_NO_CONTENT)
async def archive_camera(
    camera_id: uuid.UUID,
    principal: Principal = Depends(require_permission("cctv.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> Response:
    tenant_id = ensure_tenant(principal)
    await cctv_service.archive_camera(
        session,
        camera_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/cameras/{camera_id}/live", response_model=CameraLiveRead)
async def get_camera_live_stream(
    camera_id: uuid.UUID,
    principal: Principal = Depends(require_permission("cctv.read")),
    session: AsyncSession = Depends(get_db),
) -> CameraLiveRead:
    tenant_id = ensure_tenant(principal)
    return await cctv_service.get_live_stream(
        session,
        camera_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
    )


@router.get("/relay/{token}/{resource:path}")
async def stream_relay_resource(
    token: str,
    resource: str,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> Response:
    """Serve one HLS playlist or segment through a signed live link.

    The browser sends no bearer token for video requests. The signed link is the
    credential. The link is short-lived, tied to one user, tenant and camera,
    and stops working when the user or camera is disabled.
    """
    try:
        claims = cctv_relay.verify_live_token(token)
    except cctv_relay.LiveTokenError:
        raise _live_link_invalid() from None
    if not cctv_relay.is_valid_resource(resource):
        raise api_error(400, "invalid_resource", "The stream resource is not valid.")
    query = request.url.query
    if not cctv_relay.is_valid_query(query):
        raise api_error(400, "invalid_resource", "The stream query is not valid.")

    await apply_db_context(
        session,
        tenant_id=claims.tenant_id,
        user_id=claims.user_id,
        is_platform_admin=False,
    )
    user = await identity_repo.get_user_by_id(session, claims.user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        raise _live_link_invalid()
    row = await cctv_repo.get_camera_with_vehicle(
        session, claims.camera_id, tenant_id=claims.tenant_id
    )
    if row is None:
        raise api_error(404, "not_found", "Camera not found.")
    camera, _vehicle = row
    if camera.status != "active":
        raise api_error(409, "camera_inactive", "Camera is not active.")
    if not cctv_relay.requires_relay(camera.stream_protocol, camera.stream_url):
        raise _live_link_invalid()
    try:
        status_code, media_type, content = await cctv_relay.fetch_relay_resource(
            camera.id, resource, query
        )
    except cctv_relay.RelayError as exc:
        raise api_error(502, "relay_unavailable", str(exc)) from None
    return Response(
        content=content,
        status_code=status_code,
        media_type=media_type,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/recordings", response_model=Page[RecordingRead])
async def list_recordings(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    camera_id: uuid.UUID | None = Query(default=None),
    vehicle_id: uuid.UUID | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    from_time: datetime | None = Query(default=None, alias="from"),
    to_time: datetime | None = Query(default=None, alias="to"),
    principal: Principal = Depends(require_permission("cctv.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[RecordingRead]:
    tenant_id = ensure_tenant(principal)
    status_value: str | None = None
    if status_filter is not None:
        status_value = status_filter.strip().lower()
        if status_value not in RECORDING_STATUSES:
            raise api_error(
                400,
                "invalid_status",
                f"Status must be one of: {', '.join(RECORDING_STATUSES)}.",
            )
    return await cctv_service.list_recordings(
        session,
        tenant_id=tenant_id,
        page=page,
        page_size=page_size,
        camera_id=camera_id,
        vehicle_id=vehicle_id,
        status=status_value,
        from_time=from_time,
        to_time=to_time,
    )


@router.post("/recordings", response_model=RecordingRead, status_code=status.HTTP_201_CREATED)
async def create_recording(
    payload: RecordingCreate,
    principal: Principal = Depends(require_permission("cctv.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> RecordingRead:
    tenant_id = ensure_tenant(principal)
    return await cctv_service.create_recording(
        session,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.get("/recordings/{recording_id}", response_model=RecordingRead)
async def get_recording(
    recording_id: uuid.UUID,
    principal: Principal = Depends(require_permission("cctv.read")),
    session: AsyncSession = Depends(get_db),
) -> RecordingRead:
    tenant_id = ensure_tenant(principal)
    return await cctv_service.get_recording(session, recording_id, tenant_id=tenant_id)


@router.get("/recordings/{recording_id}/playback", response_model=RecordingPlaybackRead)
async def get_recording_playback(
    recording_id: uuid.UUID,
    principal: Principal = Depends(require_permission("cctv.read")),
    session: AsyncSession = Depends(get_db),
) -> RecordingPlaybackRead:
    tenant_id = ensure_tenant(principal)
    return await cctv_service.get_recording_playback(
        session, recording_id, tenant_id=tenant_id
    )


@router.delete("/recordings/{recording_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_recording(
    recording_id: uuid.UUID,
    principal: Principal = Depends(require_permission("cctv.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> Response:
    tenant_id = ensure_tenant(principal)
    await cctv_service.delete_recording(
        session,
        recording_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
