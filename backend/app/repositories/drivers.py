"""Tenant-scoped driver queries."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fleet import Driver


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


async def list_drivers(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    search: str | None,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Driver], int]:
    conditions = [Driver.tenant_id == tenant_id, Driver.deleted_at.is_(None)]
    if status is not None:
        conditions.append(Driver.status == status)
    if search:
        term = f"%{search.strip().lower()}%"
        conditions.append(
            or_(
                func.lower(Driver.full_name).like(term),
                func.lower(Driver.phone).like(term),
                func.lower(Driver.license_number).like(term),
            )
        )
    total = await session.scalar(select(func.count()).select_from(Driver).where(*conditions))
    rows = await session.scalars(
        select(Driver)
        .where(*conditions)
        .order_by(Driver.created_at.desc(), Driver.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return list(rows), int(total or 0)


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