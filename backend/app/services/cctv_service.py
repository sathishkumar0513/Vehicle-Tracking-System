"""Vehicle CCTV services: camera management, live access and recordings."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.models.cctv import CctvCamera, CctvRecording
from app.models.fleet import Vehicle
from app.repositories import audit as audit_repo
from app.repositories import cctv as repo
from app.repositories import fleet as fleet_repo
from app.schemas.cctv import (
    CameraCreate,
    CameraLiveRead,
    CameraRead,
    CameraUpdate,
    RecordingCreate,
    RecordingPlaybackRead,
    RecordingRead,
)
from app.schemas.common import Page
from app.services import cctv_relay

_TEXT_FIELDS = ("name", "stream_url", "stream_protocol", "resolution")


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def mask_stream_url(url: str) -> str:
    """Hide the password in a camera URL before the URL leaves the server."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if "@" not in parts.netloc:
        return url
    userinfo, _, hostport = parts.netloc.rpartition("@")
    if ":" not in userinfo:
        return url
    username, _, _password = userinfo.partition(":")
    return urlunsplit(
        (parts.scheme, f"{username}:***@{hostport}", parts.path, parts.query, parts.fragment)
    )


def _camera_snapshot(camera: CctvCamera) -> dict[str, object]:
    return {
        "vehicle_id": str(camera.vehicle_id),
        "name": camera.name,
        "channel": camera.channel,
        "position": camera.position,
        "status": camera.status,
        "stream_url": mask_stream_url(camera.stream_url),
        "stream_protocol": camera.stream_protocol,
        "resolution": camera.resolution,
        "fps": camera.fps,
        "recording_enabled": camera.recording_enabled,
    }


def _recording_snapshot(recording: CctvRecording) -> dict[str, object]:
    return {
        "camera_id": str(recording.camera_id),
        "vehicle_id": str(recording.vehicle_id),
        "started_at": recording.started_at.isoformat(),
        "ended_at": recording.ended_at.isoformat() if recording.ended_at else None,
        "duration_seconds": recording.duration_seconds,
        "file_size_bytes": recording.file_size_bytes,
        "storage_path": recording.storage_path,
        "playback_url": recording.playback_url,
        "format": recording.format,
        "trigger": recording.trigger,
        "status": recording.status,
    }


def _to_camera_read(camera: CctvCamera, registration_number: str | None) -> CameraRead:
    return CameraRead(
        id=camera.id,
        vehicle_id=camera.vehicle_id,
        registration_number=registration_number,
        name=camera.name,
        channel=camera.channel,
        position=camera.position,
        status=camera.status,
        stream_url=mask_stream_url(camera.stream_url),
        stream_protocol=camera.stream_protocol,
        resolution=camera.resolution,
        fps=camera.fps,
        recording_enabled=camera.recording_enabled,
        last_seen_at=camera.last_seen_at,
        created_at=camera.created_at,
        updated_at=camera.updated_at,
    )


def _to_recording_read(
    recording: CctvRecording, camera: CctvCamera, vehicle: Vehicle
) -> RecordingRead:
    return RecordingRead(
        id=recording.id,
        camera_id=recording.camera_id,
        camera_name=camera.name,
        vehicle_id=recording.vehicle_id,
        registration_number=vehicle.registration_number,
        started_at=recording.started_at,
        ended_at=recording.ended_at,
        duration_seconds=recording.duration_seconds,
        file_size_bytes=recording.file_size_bytes,
        storage_path=recording.storage_path,
        playback_url=recording.playback_url,
        format=recording.format,
        trigger=recording.trigger,
        status=recording.status,
        created_at=recording.created_at,
    )


async def list_cameras(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    page: int,
    page_size: int,
    search: str | None,
    status: str | None,
    vehicle_id: uuid.UUID | None,
) -> Page[CameraRead]:
    rows, total = await repo.list_cameras(
        session,
        tenant_id=tenant_id,
        search=search,
        status=status,
        vehicle_id=vehicle_id,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return Page(
        items=[_to_camera_read(camera, registration) for camera, registration in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_camera(
    session: AsyncSession, camera_id: uuid.UUID, *, tenant_id: uuid.UUID
) -> CameraRead:
    row = await repo.get_camera_with_vehicle(session, camera_id, tenant_id=tenant_id)
    if row is None:
        raise api_error(404, "not_found", "Camera not found.")
    camera, vehicle = row
    return _to_camera_read(camera, vehicle.registration_number)


async def create_camera(
    session: AsyncSession,
    payload: CameraCreate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> CameraRead:
    vehicle = await fleet_repo.get_vehicle(
        session, payload.vehicle_id, tenant_id=tenant_id
    )
    if vehicle is None:
        raise api_error(404, "not_found", "Vehicle not found.")
    existing = await repo.get_camera_by_channel(
        session,
        tenant_id=tenant_id,
        vehicle_id=vehicle.id,
        channel=payload.channel,
    )
    if existing is not None:
        raise api_error(
            409,
            "camera_channel_exists",
            "This vehicle already has a camera on this channel.",
        )

    camera = CctvCamera(
        tenant_id=tenant_id,
        vehicle_id=vehicle.id,
        name=payload.name,
        channel=payload.channel,
        position=payload.position,
        status=payload.status,
        stream_url=payload.stream_url,
        stream_protocol=payload.stream_protocol,
        resolution=payload.resolution,
        fps=payload.fps,
        recording_enabled=payload.recording_enabled,
        created_by=actor_user_id,
        updated_by=actor_user_id,
    )
    session.add(camera)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(
            409,
            "camera_channel_exists",
            "This vehicle already has a camera on this channel.",
        ) from None
    await session.refresh(camera)

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="cctv_camera.create",
        resource_type="cctv_camera",
        resource_id=str(camera.id),
        after=_camera_snapshot(camera),
        meta=meta,
    )
    return _to_camera_read(camera, vehicle.registration_number)


async def update_camera(
    session: AsyncSession,
    camera_id: uuid.UUID,
    payload: CameraUpdate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> CameraRead:
    row = await repo.get_camera_with_vehicle(session, camera_id, tenant_id=tenant_id)
    if row is None:
        raise api_error(404, "not_found", "Camera not found.")
    camera, vehicle = row
    before = _camera_snapshot(camera)
    changes = payload.model_dump(exclude_unset=True)

    if changes.get("channel") is not None:
        new_channel = changes.pop("channel")
        if new_channel != camera.channel:
            conflict = await repo.get_camera_by_channel(
                session,
                tenant_id=tenant_id,
                vehicle_id=camera.vehicle_id,
                channel=new_channel,
                exclude_camera_id=camera.id,
            )
            if conflict is not None:
                raise api_error(
                    409,
                    "camera_channel_exists",
                    "This vehicle already has a camera on this channel.",
                )
            camera.channel = new_channel
    else:
        changes.pop("channel", None)

    for field in _TEXT_FIELDS:
        if field in changes:
            value = changes.pop(field)
            if field in ("name", "stream_url", "stream_protocol") and value is None:
                continue
            # The edit form shows the masked URL. Keep the saved URL when the
            # user did not change it.
            if field == "stream_url" and value is not None:
                if value.strip() == mask_stream_url(camera.stream_url):
                    continue
            setattr(camera, field, _clean_text(value))
    if "position" in changes and changes["position"] is not None:
        camera.position = changes.pop("position")
    if "status" in changes and changes["status"] is not None:
        camera.status = changes.pop("status")
    if "fps" in changes:
        camera.fps = changes.pop("fps")
    if "recording_enabled" in changes and changes["recording_enabled"] is not None:
        camera.recording_enabled = changes.pop("recording_enabled")
    camera.updated_by = actor_user_id

    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(
            409,
            "camera_channel_exists",
            "This vehicle already has a camera on this channel.",
        ) from None
    await session.refresh(camera)

    # Drop the relay path when the source or status changes so an old live URL
    # stops working. The next live request adds the path again.
    relayed_before = cctv_relay.requires_relay(
        str(before["stream_protocol"]), str(before["stream_url"])
    )
    relayed_after = cctv_relay.requires_relay(camera.stream_protocol, camera.stream_url)
    if (
        before["stream_protocol"] != camera.stream_protocol
        or before["status"] != camera.status
        or (before["stream_url"] != mask_stream_url(camera.stream_url))
    ) and (relayed_before or relayed_after):
        await cctv_relay.remove_relay_path(camera.id)

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="cctv_camera.update",
        resource_type="cctv_camera",
        resource_id=str(camera.id),
        before=before,
        after=_camera_snapshot(camera),
        meta=meta,
    )
    return _to_camera_read(camera, vehicle.registration_number)


async def archive_camera(
    session: AsyncSession,
    camera_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> None:
    camera = await repo.get_camera(session, camera_id, tenant_id=tenant_id)
    if camera is None:
        raise api_error(404, "not_found", "Camera not found.")
    before = _camera_snapshot(camera)
    camera.deleted_at = datetime.now(timezone.utc)
    camera.updated_by = actor_user_id
    await session.flush()
    if cctv_relay.requires_relay(camera.stream_protocol, camera.stream_url):
        await cctv_relay.remove_relay_path(camera.id)
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="cctv_camera.archive",
        resource_type="cctv_camera",
        resource_id=str(camera.id),
        before=before,
        after=None,
        meta=meta,
    )


async def get_live_stream(
    session: AsyncSession,
    camera_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
) -> CameraLiveRead:
    row = await repo.get_camera_with_vehicle(session, camera_id, tenant_id=tenant_id)
    if row is None:
        raise api_error(404, "not_found", "Camera not found.")
    camera, vehicle = row
    if camera.status != "active":
        raise api_error(409, "camera_inactive", "Camera is not active.")
    if camera.stream_protocol == "webrtc":
        raise api_error(
            409,
            "live_unsupported",
            "WebRTC live view is not supported. Set the camera stream to RTSP.",
        )

    # RTSP cameras (and URLs with credentials) stay on the server. The relay
    # republishes the stream as HLS, and the backend proxy serves it through a
    # short-lived signed link for this user and camera.
    if cctv_relay.requires_relay(camera.stream_protocol, camera.stream_url):
        try:
            await cctv_relay.ensure_relay_path(camera.id, camera.stream_url)
            token = cctv_relay.create_live_token(
                camera_id=camera.id,
                tenant_id=tenant_id,
                user_id=actor_user_id,
            )
        except cctv_relay.RelayError as exc:
            raise api_error(503, "relay_unavailable", str(exc)) from None
        playback_protocol = "hls"
        playback_url = cctv_relay.live_proxy_url(token)
        relayed = True
        expires_in = get_settings().cctv_live_token_ttl_seconds
    else:
        playback_protocol = camera.stream_protocol
        playback_url = camera.stream_url
        relayed = False
        expires_in = None

    return CameraLiveRead(
        camera_id=camera.id,
        vehicle_id=camera.vehicle_id,
        registration_number=vehicle.registration_number,
        name=camera.name,
        status=camera.status,
        stream_protocol=playback_protocol,
        stream_url=playback_url,
        relayed=relayed,
        expires_in_seconds=expires_in,
        available=True,
    )


async def list_recordings(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    page: int,
    page_size: int,
    camera_id: uuid.UUID | None,
    vehicle_id: uuid.UUID | None,
    status: str | None,
    from_time: datetime | None,
    to_time: datetime | None,
) -> Page[RecordingRead]:
    if from_time is not None and to_time is not None:
        start = from_time if from_time.tzinfo else from_time.replace(tzinfo=timezone.utc)
        end = to_time if to_time.tzinfo else to_time.replace(tzinfo=timezone.utc)
        if start > end:
            raise api_error(400, "invalid_time_range", "The from time must be before the to time.")
    rows, total = await repo.list_recordings(
        session,
        tenant_id=tenant_id,
        camera_id=camera_id,
        vehicle_id=vehicle_id,
        status=status,
        from_time=from_time,
        to_time=to_time,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return Page(
        items=[
            _to_recording_read(recording, camera, vehicle)
            for recording, camera, vehicle in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_recording(
    session: AsyncSession, recording_id: uuid.UUID, *, tenant_id: uuid.UUID
) -> RecordingRead:
    row = await repo.get_recording(session, recording_id, tenant_id=tenant_id)
    if row is None:
        raise api_error(404, "not_found", "Recording not found.")
    recording, camera, vehicle = row
    return _to_recording_read(recording, camera, vehicle)


async def create_recording(
    session: AsyncSession,
    payload: RecordingCreate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> RecordingRead:
    camera = await repo.get_camera(session, payload.camera_id, tenant_id=tenant_id)
    if camera is None:
        raise api_error(404, "not_found", "Camera not found.")
    if camera.status != "active":
        raise api_error(409, "camera_inactive", "Camera is not active.")
    vehicle = await fleet_repo.get_vehicle(
        session, camera.vehicle_id, tenant_id=tenant_id, include_archived=True
    )
    if vehicle is None:
        raise api_error(404, "not_found", "Vehicle not found.")

    started_at = (
        payload.started_at
        if payload.started_at.tzinfo
        else payload.started_at.replace(tzinfo=timezone.utc)
    )
    ended_at = payload.ended_at
    if ended_at is not None and ended_at.tzinfo is None:
        ended_at = ended_at.replace(tzinfo=timezone.utc)
    duration_seconds = (
        int((ended_at - started_at).total_seconds()) if ended_at is not None else None
    )

    recording = CctvRecording(
        tenant_id=tenant_id,
        camera_id=camera.id,
        vehicle_id=camera.vehicle_id,
        started_at=started_at,
        ended_at=ended_at,
        duration_seconds=duration_seconds,
        file_size_bytes=payload.file_size_bytes,
        storage_path=payload.storage_path,
        playback_url=payload.playback_url,
        format=payload.format,
        trigger=payload.trigger,
        status=payload.status,
    )
    session.add(recording)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(400, "invalid_recording", "The recording data is not valid.") from None
    await session.refresh(recording)

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="cctv_recording.create",
        resource_type="cctv_recording",
        resource_id=str(recording.id),
        after=_recording_snapshot(recording),
        meta=meta,
    )
    return _to_recording_read(recording, camera, vehicle)


async def get_recording_playback(
    session: AsyncSession, recording_id: uuid.UUID, *, tenant_id: uuid.UUID
) -> RecordingPlaybackRead:
    row = await repo.get_recording(session, recording_id, tenant_id=tenant_id)
    if row is None:
        raise api_error(404, "not_found", "Recording not found.")
    recording, _camera, _vehicle = row
    if recording.status != "available" or (
        recording.playback_url is None and recording.storage_path is None
    ):
        raise api_error(
            409,
            "playback_unavailable",
            "This recording has no playback file.",
        )
    return RecordingPlaybackRead(
        recording_id=recording.id,
        format=recording.format,
        playback_url=recording.playback_url,
        storage_path=recording.storage_path,
        available=True,
    )


async def delete_recording(
    session: AsyncSession,
    recording_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> None:
    recording = await repo.get_recording(session, recording_id, tenant_id=tenant_id)
    if recording is None:
        raise api_error(404, "not_found", "Recording not found.")
    stored, _camera, _vehicle = recording
    before = _recording_snapshot(stored)
    stored.deleted_at = datetime.now(timezone.utc)
    await session.flush()
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="cctv_recording.delete",
        resource_type="cctv_recording",
        resource_id=str(stored.id),
        before=before,
        after=None,
        meta=meta,
    )
