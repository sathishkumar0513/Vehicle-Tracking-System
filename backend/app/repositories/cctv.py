"""Tenant-scoped data access for vehicle CCTV cameras and recordings."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.cctv import CctvCamera, CctvRecording
from app.models.fleet import Vehicle


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _vehicle_join():
    return (Vehicle.tenant_id == CctvCamera.tenant_id) & (Vehicle.id == CctvCamera.vehicle_id)


async def get_camera(
    session: AsyncSession,
    camera_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    include_archived: bool = False,
) -> CctvCamera | None:
    conditions = [CctvCamera.id == camera_id, CctvCamera.tenant_id == tenant_id]
    camera = await session.scalar(select(CctvCamera).where(*conditions))
    if camera is None:
        return None
    if not include_archived and camera.deleted_at is not None:
        return None
    return camera


async def get_camera_with_vehicle(
    session: AsyncSession,
    camera_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
) -> tuple[CctvCamera, Vehicle] | None:
    conditions = [
        CctvCamera.id == camera_id,
        CctvCamera.deleted_at.is_(None),
        CctvCamera.tenant_id == tenant_id,
    ]
    row = (
        await session.execute(
            select(CctvCamera, Vehicle).join(Vehicle, _vehicle_join()).where(*conditions)
        )
    ).first()
    return (row[0], row[1]) if row is not None else None


async def get_camera_by_channel(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    channel: int,
    exclude_camera_id: uuid.UUID | None = None,
) -> CctvCamera | None:
    conditions = [
        CctvCamera.tenant_id == tenant_id,
        CctvCamera.deleted_at.is_(None),
        CctvCamera.vehicle_id == vehicle_id,
        CctvCamera.channel == channel,
    ]
    if exclude_camera_id is not None:
        conditions.append(CctvCamera.id != exclude_camera_id)
    return await session.scalar(select(CctvCamera).where(*conditions))


async def list_cameras(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    search: str | None,
    status: str | None,
    vehicle_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[list[tuple[CctvCamera, str]], int]:
    conditions = [CctvCamera.tenant_id == tenant_id, CctvCamera.deleted_at.is_(None)]
    if status:
        conditions.append(CctvCamera.status == status)
    if vehicle_id is not None:
        conditions.append(CctvCamera.vehicle_id == vehicle_id)
    if search:
        pattern = _like(search.strip())
        conditions.append(
            or_(
                CctvCamera.name.ilike(pattern, escape="\\"),
                CctvCamera.stream_url.ilike(pattern, escape="\\"),
                Vehicle.registration_number.ilike(pattern, escape="\\"),
            )
        )

    total = await session.scalar(
        select(func.count())
        .select_from(CctvCamera)
        .join(Vehicle, _vehicle_join())
        .where(*conditions)
    )
    rows = await session.execute(
        select(CctvCamera, Vehicle.registration_number)
        .join(Vehicle, _vehicle_join())
        .where(*conditions)
        .order_by(Vehicle.registration_number, CctvCamera.channel)
        .limit(limit)
        .offset(offset)
    )
    return [(row[0], row[1]) for row in rows.all()], int(total or 0)


async def get_recording(
    session: AsyncSession,
    recording_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
) -> tuple[CctvRecording, CctvCamera, Vehicle] | None:
    conditions = [
        CctvRecording.id == recording_id,
        CctvRecording.tenant_id == tenant_id,
        CctvRecording.deleted_at.is_(None),
    ]
    row = (
        await session.execute(
            select(CctvRecording, CctvCamera, Vehicle)
            .join(
                CctvCamera,
                (CctvCamera.tenant_id == CctvRecording.tenant_id)
                & (CctvCamera.id == CctvRecording.camera_id),
            )
            .join(
                Vehicle,
                (Vehicle.tenant_id == CctvRecording.tenant_id)
                & (Vehicle.id == CctvRecording.vehicle_id),
            )
            .where(*conditions)
        )
    ).first()
    return (row[0], row[1], row[2]) if row is not None else None


async def list_recordings(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    camera_id: uuid.UUID | None,
    vehicle_id: uuid.UUID | None,
    status: str | None,
    from_time: datetime | None,
    to_time: datetime | None,
    limit: int,
    offset: int,
) -> tuple[list[tuple[CctvRecording, CctvCamera, Vehicle]], int]:
    conditions = [CctvRecording.tenant_id == tenant_id, CctvRecording.deleted_at.is_(None)]
    if camera_id is not None:
        conditions.append(CctvRecording.camera_id == camera_id)
    if vehicle_id is not None:
        conditions.append(CctvRecording.vehicle_id == vehicle_id)
    if status:
        conditions.append(CctvRecording.status == status)
    if from_time is not None:
        conditions.append(CctvRecording.started_at >= from_time)
    if to_time is not None:
        conditions.append(CctvRecording.started_at <= to_time)

    total = await session.scalar(
        select(func.count()).select_from(CctvRecording).where(*conditions)
    )
    rows = await session.execute(
        select(CctvRecording, CctvCamera, Vehicle)
        .join(
            CctvCamera,
            (CctvCamera.tenant_id == CctvRecording.tenant_id)
            & (CctvCamera.id == CctvRecording.camera_id),
        )
        .join(
            Vehicle,
            (Vehicle.tenant_id == CctvRecording.tenant_id)
            & (Vehicle.id == CctvRecording.vehicle_id),
        )
        .where(*conditions)
        .order_by(CctvRecording.started_at.desc(), CctvRecording.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    return [(row[0], row[1], row[2]) for row in rows.all()], int(total or 0)
