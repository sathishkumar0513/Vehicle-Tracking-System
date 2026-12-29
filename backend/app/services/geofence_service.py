"""Geofence services."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import api_error
from app.models.geofences import Geofence, GeofenceState
from app.repositories import alerts as alert_repo
from app.schemas.geofence import GeofenceCreate, GeofenceUpdate


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371000.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def is_inside(geofence: Geofence, latitude: float, longitude: float) -> bool:
    if geofence.shape_type == "circle":
        if geofence.center_latitude is None or geofence.center_longitude is None or geofence.radius_m is None:
            return False
        return _haversine_m(geofence.center_latitude, geofence.center_longitude, latitude, longitude) <= geofence.radius_m
    if geofence.shape_type == "polygon" and geofence.polygon:
        # Points are [lat, lon]; ray casting on (lon, lat).
        poly = geofence.polygon
        inside = False
        prev_lat, prev_lon = poly[-1]
        for lat, lon in poly:
            if (lon > longitude) != (prev_lon > longitude) and (
                latitude < (prev_lat - lat) * (longitude - lon) / (prev_lon - lon) + lat
            ):
                inside = not inside
            prev_lat, prev_lon = lat, lon
        return inside
    return False


async def list_geofences(
    session: AsyncSession, *, tenant_id: uuid.UUID, vehicle_id: uuid.UUID | None = None
) -> list[Geofence]:
    stmt = select(Geofence).where(Geofence.tenant_id == tenant_id, Geofence.deleted_at.is_(None))
    if vehicle_id is not None:
        stmt = stmt.where((Geofence.vehicle_id.is_(None)) | (Geofence.vehicle_id == vehicle_id))
    stmt = stmt.order_by(Geofence.created_at.desc())
    return list((await session.execute(stmt)).scalars().all())


async def get_geofence(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    geofence_id: uuid.UUID,
    for_update: bool = False,
) -> Geofence | None:
    stmt = select(Geofence).where(
        Geofence.id == geofence_id,
        Geofence.tenant_id == tenant_id,
        Geofence.deleted_at.is_(None),
    )
    if for_update:
        stmt = stmt.with_for_update()
    return (await session.execute(stmt)).scalar_one_or_none()


async def create_geofence(
    session: AsyncSession, *, tenant_id: uuid.UUID, payload: GeofenceCreate, created_by: uuid.UUID | None
) -> Geofence:
    geofence = Geofence(
        tenant_id=tenant_id,
        name=payload.name,
        description=payload.description,
        shape_type=payload.shape_type,
        center_latitude=payload.center_latitude,
        center_longitude=payload.center_longitude,
        radius_m=payload.radius_m,
        polygon=payload.polygon,
        vehicle_id=payload.vehicle_id,
        is_active=payload.is_active,
        created_by=created_by,
    )
    session.add(geofence)
    await session.flush()
    return geofence


async def update_geofence(session: AsyncSession, *, geofence: Geofence, payload: GeofenceUpdate) -> Geofence:
    for field in (
        "name",
        "description",
        "shape_type",
        "center_latitude",
        "center_longitude",
        "radius_m",
        "polygon",
        "vehicle_id",
        "is_active",
    ):
        value = getattr(payload, field)
        if value is not None:
            setattr(geofence, field, value)
    geofence.updated_at = datetime.now(timezone.utc)
    return geofence


async def delete_geofence(session: AsyncSession, *, geofence: Geofence) -> None:
    rule_names = await alert_repo.list_rule_names_using_geofence(
        session, tenant_id=geofence.tenant_id, geofence_id=geofence.id
    )
    if rule_names:
        raise api_error(
            409,
            "geofence_in_use",
            "This geofence is used by alert rules: "
            + ", ".join(rule_names)
            + ". Remove it from those rules before you delete the geofence.",
            details={"rule_count": len(rule_names), "rule_names": rule_names},
        )
    geofence.deleted_at = datetime.now(timezone.utc)
    geofence.is_active = False


async def get_state(
    session: AsyncSession, *, tenant_id: uuid.UUID, vehicle_id: uuid.UUID, geofence_id: uuid.UUID
) -> GeofenceState | None:
    stmt = select(GeofenceState).where(
        GeofenceState.tenant_id == tenant_id,
        GeofenceState.vehicle_id == vehicle_id,
        GeofenceState.geofence_id == geofence_id,
    )
    return (await session.execute(stmt)).scalar_one_or_none()


async def set_state(
    session: AsyncSession, *, tenant_id: uuid.UUID, vehicle_id: uuid.UUID, geofence_id: uuid.UUID, inside: bool
) -> None:
    existing = await get_state(session, tenant_id=tenant_id, vehicle_id=vehicle_id, geofence_id=geofence_id)
    now = datetime.now(timezone.utc)
    if existing is None:
        session.add(
            GeofenceState(
                tenant_id=tenant_id,
                vehicle_id=vehicle_id,
                geofence_id=geofence_id,
                inside=inside,
                updated_at=now,
            )
        )
    else:
        existing.inside = inside
        existing.updated_at = now
