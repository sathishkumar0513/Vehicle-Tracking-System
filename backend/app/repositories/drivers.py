"""Tenant-scoped driver queries."""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fleet import Driver, Vehicle


def _vehicle_join():
    return (Vehicle.tenant_id == Driver.tenant_id) & (Vehicle.id == Driver.vehicle_id)


async def get_driver(
    session: AsyncSession, *, tenant_id: uuid.UUID, driver_id: uuid.UUID
) -> Driver | None:
    return await session.scalar(
        select(Driver).where(
            Driver.tenant_id == tenant_id,
            Driver.id == driver_id,
            Driver.deleted_at.is_(None),
        )
    )


async def get_driver_with_vehicle(
    session: AsyncSession, *, tenant_id: uuid.UUID, driver_id: uuid.UUID
) -> tuple[Driver, str | None] | None:
    row = (
        await session.execute(
            select(Driver, Vehicle.registration_number)
            .outerjoin(Vehicle, _vehicle_join())
            .where(
                Driver.tenant_id == tenant_id,
                Driver.id == driver_id,
                Driver.deleted_at.is_(None),
            )
        )
    ).first()
    return (row[0], row[1]) if row is not None else None


async def list_drivers(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    search: str | None,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[tuple[Driver, str | None]], int]:
    conditions = [Driver.tenant_id == tenant_id, Driver.deleted_at.is_(None)]
    if status is not None:
        conditions.append(Driver.status == status)
    if search:
        pattern = f"%{search.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(Driver.full_name).like(pattern),
                func.lower(Driver.phone).like(pattern),
                func.lower(Driver.license_number).like(pattern),
                func.lower(Vehicle.registration_number).like(pattern),
            )
        )
    total = await session.scalar(
        select(func.count())
        .select_from(Driver)
        .outerjoin(Vehicle, _vehicle_join())
        .where(*conditions)
    )
    rows = await session.execute(
        select(Driver, Vehicle.registration_number)
        .outerjoin(Vehicle, _vehicle_join())
        .where(*conditions)
        .order_by(Driver.created_at.desc(), Driver.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [(row[0], row[1]) for row in rows.all()], int(total or 0)


async def get_by_license(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    license_number: str,
    exclude_driver_id: uuid.UUID | None = None,
) -> Driver | None:
    conditions = [
        Driver.tenant_id == tenant_id,
        Driver.deleted_at.is_(None),
        Driver.license_number == license_number,
    ]
    if exclude_driver_id is not None:
        conditions.append(Driver.id != exclude_driver_id)
    return await session.scalar(select(Driver).where(*conditions))
