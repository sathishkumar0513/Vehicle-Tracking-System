"""Tenant-scoped reads for current positions, position history and routes.

Every query runs in an AsyncSession that carries the RLS tenant context.
Explicit tenant_id filters are added on top of RLS as defense in depth.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alerts import Alert
from app.models.fleet import GpsDevice, Vehicle, VehicleCategory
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


async def list_alerts_since(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_ids: set[uuid.UUID],
    after_time: datetime,
    after_id: uuid.UUID | None,
    limit: int,
) -> list[Alert]:
    """Alerts after the (after_time, after_id) cursor for active vehicles.

    When after_id is None the bound is inclusive (`created_at >= after_time`),
    so the first poll after subscribe includes alerts created at that instant.
    """
    if not vehicle_ids:
        return []
    if after_id is None:
        cursor = Alert.created_at >= after_time
    else:
        cursor = or_(
            Alert.created_at > after_time,
            and_(Alert.created_at == after_time, Alert.id > after_id),
        )
    rows = await session.scalars(
        select(Alert)
        .join(
            Vehicle,
            (Vehicle.tenant_id == Alert.tenant_id) & (Vehicle.id == Alert.vehicle_id),
        )
        .where(
            Alert.tenant_id == tenant_id,
            Alert.vehicle_id.in_(vehicle_ids),
            cursor,
            Vehicle.deleted_at.is_(None),
        )
        .order_by(Alert.created_at.asc(), Alert.id.asc())
        .limit(limit)
    )
    return list(rows)


async def mark_current_position_offline(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID,
    last_comm: datetime,
    now: datetime,
) -> int:
    """Set status offline only if the device has not reported since last_comm."""
    result = await session.execute(
        update(CurrentPosition)
        .where(
            CurrentPosition.tenant_id == tenant_id,
            CurrentPosition.device_id == device_id,
            CurrentPosition.status != "offline",
            exists(
                select(GpsDevice.id).where(
                    GpsDevice.tenant_id == tenant_id,
                    GpsDevice.id == device_id,
                    GpsDevice.last_communication_at == last_comm,
                )
            ),
        )
        .values(status="offline", updated_at=now)
    )
    return int(result.rowcount or 0)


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
