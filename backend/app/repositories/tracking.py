"""Tenant-scoped reads for current positions, position history and routes.

Every query runs in an AsyncSession that carries the RLS tenant context.
Explicit tenant_id filters are added on top of RLS as defense in depth.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fleet import Vehicle, VehicleCategory
from app.models.tracking import CurrentPosition, Position


async def list_current_positions(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID | None,
    status: str | None,
) -> list[tuple[CurrentPosition, Vehicle, VehicleCategory]]:
    conditions = [
        CurrentPosition.tenant_id == tenant_id,
        Vehicle.deleted_at.is_(None),
    ]
    if vehicle_id is not None:
        conditions.append(CurrentPosition.vehicle_id == vehicle_id)
    if status is not None:
        conditions.append(CurrentPosition.status == status)

    rows = await session.execute(
        select(CurrentPosition, Vehicle, VehicleCategory)
        .join(
            Vehicle,
            (Vehicle.tenant_id == CurrentPosition.tenant_id)
            & (Vehicle.id == CurrentPosition.vehicle_id),
        )
        .join(VehicleCategory, VehicleCategory.id == Vehicle.category_id)
        .where(*conditions)
        .order_by(Vehicle.registration_number)
    )
    return [(row[0], row[1], row[2]) for row in rows.all()]


def _position_filters(
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID | None,
    device_id: uuid.UUID | None,
    from_time: datetime,
    to_time: datetime,
) -> list:
    conditions = [
        Position.tenant_id == tenant_id,
        Position.fix_time >= from_time,
        Position.fix_time <= to_time,
    ]
    if vehicle_id is not None:
        conditions.append(Position.vehicle_id == vehicle_id)
    if device_id is not None:
        conditions.append(Position.device_id == device_id)
    return conditions


async def list_position_history(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID | None,
    device_id: uuid.UUID | None,
    from_time: datetime,
    to_time: datetime,
    limit: int,
    offset: int,
) -> tuple[list[Position], int]:
    conditions = _position_filters(
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        device_id=device_id,
        from_time=from_time,
        to_time=to_time,
    )
    total = await session.scalar(select(func.count()).select_from(Position).where(*conditions))
    rows = await session.scalars(
        select(Position)
        .where(*conditions)
        .order_by(Position.fix_time.desc(), Position.traccar_position_id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), int(total or 0)


async def list_positions_for_route(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    from_time: datetime,
    to_time: datetime,
) -> list[Position]:
    rows = await session.scalars(
        select(Position)
        .where(
            Position.tenant_id == tenant_id,
            Position.vehicle_id == vehicle_id,
            Position.fix_time >= from_time,
            Position.fix_time <= to_time,
        )
        .order_by(Position.fix_time.asc(), Position.traccar_position_id.asc())
    )
    return list(rows)


async def list_authorized_vehicle_ids(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_ids: set[uuid.UUID],
) -> set[uuid.UUID]:
    """Return the subset of vehicle_ids that are active vehicles in this tenant."""
    if not vehicle_ids:
        return set()
    rows = await session.scalars(
        select(Vehicle.id).where(
            Vehicle.tenant_id == tenant_id,
            Vehicle.id.in_(vehicle_ids),
            Vehicle.deleted_at.is_(None),
        )
    )
    return set(rows)


async def list_current_states(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_ids: set[uuid.UUID],
) -> list[CurrentPosition]:
    """Current positions for active vehicles in this tenant."""
    if not vehicle_ids:
        return []
    rows = await session.scalars(
        select(CurrentPosition)
        .join(
            Vehicle,
            (Vehicle.tenant_id == CurrentPosition.tenant_id)
            & (Vehicle.id == CurrentPosition.vehicle_id),
        )
        .where(
            CurrentPosition.tenant_id == tenant_id,
            CurrentPosition.vehicle_id.in_(vehicle_ids),
            Vehicle.deleted_at.is_(None),
        )
    )
    return list(rows)
