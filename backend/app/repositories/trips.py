"""Tenant-scoped trip queries.

Every query runs in an AsyncSession with the RLS tenant context. Explicit
tenant_id filters are added on top of RLS as defense in depth.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fleet import Driver, Vehicle
from app.models.trips import Trip, TripEvent, TripPoint


def _driver_join():
    return (Driver.tenant_id == Trip.tenant_id) & (Driver.id == Trip.driver_id)


async def get_ongoing_trip(
    session: AsyncSession, *, tenant_id: uuid.UUID, vehicle_id: uuid.UUID
) -> Trip | None:
    return await session.scalar(
        select(Trip)
        .where(
            Trip.tenant_id == tenant_id,
            Trip.vehicle_id == vehicle_id,
            Trip.status == "ongoing",
        )
        .order_by(Trip.start_time.desc())
        .limit(1)
    )


async def next_trip_point_sequence(session: AsyncSession, *, trip_id: uuid.UUID) -> int:
    max_sequence = await session.scalar(
        select(func.max(TripPoint.sequence)).where(TripPoint.trip_id == trip_id)
    )
    return int(max_sequence or 0) + 1


def _trip_filters(
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID | None,
    status: str | None,
    from_time: datetime | None,
    to_time: datetime | None,
) -> list:
    conditions: list = [Trip.tenant_id == tenant_id]
    if vehicle_id is not None:
        conditions.append(Trip.vehicle_id == vehicle_id)
    if status is not None:
        conditions.append(Trip.status == status)
    if from_time is not None:
        conditions.append(Trip.start_time >= from_time)
    if to_time is not None:
        conditions.append(Trip.start_time <= to_time)
    return conditions


async def list_trips(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID | None,
    status: str | None,
    from_time: datetime | None,
    to_time: datetime | None,
    limit: int,
    offset: int,
) -> tuple[list[tuple[Trip, Vehicle, str | None]], int]:
    conditions = _trip_filters(
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        status=status,
        from_time=from_time,
        to_time=to_time,
    )
    total = (
        await session.scalar(select(func.count()).select_from(Trip).where(*conditions)) or 0
    )
    rows = await session.execute(
        select(Trip, Vehicle, Driver.full_name)
        .join(
            Vehicle,
            (Vehicle.tenant_id == Trip.tenant_id) & (Vehicle.id == Trip.vehicle_id),
        )
        .outerjoin(Driver, _driver_join())
        .where(*conditions)
        .order_by(Trip.start_time.desc(), Trip.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [(row[0], row[1], row[2]) for row in rows.all()], int(total)


async def get_trip_with_vehicle(
    session: AsyncSession, *, trip_id: uuid.UUID, tenant_id: uuid.UUID
) -> tuple[Trip, Vehicle, str | None] | None:
    conditions = [Trip.id == trip_id, Trip.tenant_id == tenant_id]
    row = (
        await session.execute(
            select(Trip, Vehicle, Driver.full_name)
            .join(
                Vehicle,
                (Vehicle.tenant_id == Trip.tenant_id) & (Vehicle.id == Trip.vehicle_id),
            )
            .outerjoin(Driver, _driver_join())
            .where(*conditions)
        )
    ).first()
    return (row[0], row[1], row[2]) if row is not None else None


async def list_trip_points(
    session: AsyncSession, *, trip_id: uuid.UUID, tenant_id: uuid.UUID
) -> list[TripPoint]:
    conditions = [TripPoint.trip_id == trip_id, TripPoint.tenant_id == tenant_id]
    rows = await session.execute(
        select(TripPoint)
        .where(*conditions)
        .order_by(TripPoint.sequence.asc())
    )
    return list(rows.scalars().all())


async def list_trip_events(
    session: AsyncSession, *, trip_id: uuid.UUID, tenant_id: uuid.UUID
) -> list[TripEvent]:
    conditions = [TripEvent.trip_id == trip_id, TripEvent.tenant_id == tenant_id]
    rows = await session.execute(
        select(TripEvent)
        .where(*conditions)
        .order_by(TripEvent.occurred_at.asc(), TripEvent.created_at.asc())
    )
    return list(rows.scalars().all())
