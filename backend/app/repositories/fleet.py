"""Tenant-scoped data access for vehicles, GPS devices and assignments.

Every query runs in an AsyncSession that carries the RLS tenant context.
Explicit tenant_id filters are added on top of RLS as defense in depth.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.fleet import (
    DeviceAssignment,
    DeviceHealth,
    GpsDevice,
    Vehicle,
    VehicleCategory,
)


def _like(term: str) -> str:
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


async def list_categories(session: AsyncSession) -> list[VehicleCategory]:
    result = await session.scalars(select(VehicleCategory).order_by(VehicleCategory.name))
    return list(result)


async def get_category_by_code(session: AsyncSession, code: str) -> VehicleCategory | None:
    return await session.scalar(select(VehicleCategory).where(VehicleCategory.code == code))


async def get_category_by_id(session: AsyncSession, category_id: uuid.UUID) -> VehicleCategory | None:
    return await session.get(VehicleCategory, category_id)


async def get_vehicle(
    session: AsyncSession,
    vehicle_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID | None = None,
    include_archived: bool = False,
) -> Vehicle | None:
    conditions = [Vehicle.id == vehicle_id]
    if tenant_id is not None:
        conditions.append(Vehicle.tenant_id == tenant_id)
    vehicle = await session.scalar(select(Vehicle).where(*conditions))
    if vehicle is None:
        return None
    if not include_archived and vehicle.deleted_at is not None:
        return None
    return vehicle


async def get_vehicle_with_category(
    session: AsyncSession,
    vehicle_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID | None = None,
) -> tuple[Vehicle, VehicleCategory] | None:
    conditions = [Vehicle.id == vehicle_id, Vehicle.deleted_at.is_(None)]
    if tenant_id is not None:
        conditions.append(Vehicle.tenant_id == tenant_id)
    row = (
        await session.execute(
            select(Vehicle, VehicleCategory)
            .join(VehicleCategory, VehicleCategory.id == Vehicle.category_id)
            .where(*conditions)
        )
    ).first()
    return (row[0], row[1]) if row is not None else None


async def get_vehicle_by_registration(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    registration_number: str,
    *,
    exclude_vehicle_id: uuid.UUID | None = None,
) -> Vehicle | None:
    query = select(Vehicle).where(
        Vehicle.tenant_id == tenant_id,
        Vehicle.registration_number == registration_number,
        Vehicle.deleted_at.is_(None),
    )
    if exclude_vehicle_id is not None:
        query = query.where(Vehicle.id != exclude_vehicle_id)
    return await session.scalar(query)


async def list_vehicles(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    search: str | None,
    category_id: uuid.UUID | None,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[tuple[Vehicle, VehicleCategory]], int]:
    conditions = [Vehicle.tenant_id == tenant_id, Vehicle.deleted_at.is_(None)]
    if search:
        pattern = _like(search.strip())
        conditions.append(
            or_(
                Vehicle.registration_number.ilike(pattern, escape="\\"),
                Vehicle.manufacturer.ilike(pattern, escape="\\"),
                Vehicle.model.ilike(pattern, escape="\\"),
                Vehicle.chassis_number.ilike(pattern, escape="\\"),
            )
        )
    if category_id is not None:
        conditions.append(Vehicle.category_id == category_id)
    if status:
        conditions.append(Vehicle.status == status)

    total = await session.scalar(select(func.count()).select_from(Vehicle).where(*conditions))
    rows = await session.execute(
        select(Vehicle, VehicleCategory)
        .join(VehicleCategory, VehicleCategory.id == Vehicle.category_id)
        .where(*conditions)
        .order_by(Vehicle.registration_number)
        .limit(limit)
        .offset(offset)
    )
    return [(row[0], row[1]) for row in rows.all()], int(total or 0)


async def get_device(
    session: AsyncSession,
    device_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID | None = None,
    include_archived: bool = False,
) -> GpsDevice | None:
    conditions = [GpsDevice.id == device_id]
    if tenant_id is not None:
        conditions.append(GpsDevice.tenant_id == tenant_id)
    device = await session.scalar(select(GpsDevice).where(*conditions))
    if device is None:
        return None
    if not include_archived and device.deleted_at is not None:
        return None
    return device


async def get_device_by_imei(
    session: AsyncSession,
    imei: str,
    *,
    tenant_id: uuid.UUID | None = None,
    exclude_device_id: uuid.UUID | None = None,
) -> GpsDevice | None:
    conditions = [GpsDevice.imei == imei, GpsDevice.deleted_at.is_(None)]
    if tenant_id is not None:
        conditions.append(GpsDevice.tenant_id == tenant_id)
    query = select(GpsDevice).where(*conditions)
    if exclude_device_id is not None:
        query = query.where(GpsDevice.id != exclude_device_id)
    return await session.scalar(query)


async def list_devices(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    search: str | None,
    status: str | None,
    limit: int,
    offset: int,
) -> tuple[list[GpsDevice], int]:
    conditions = [GpsDevice.tenant_id == tenant_id, GpsDevice.deleted_at.is_(None)]
    if search:
        pattern = _like(search.strip())
        conditions.append(
            or_(
                GpsDevice.imei.ilike(pattern, escape="\\"),
                GpsDevice.manufacturer.ilike(pattern, escape="\\"),
                GpsDevice.model.ilike(pattern, escape="\\"),
                GpsDevice.sim_number.ilike(pattern, escape="\\"),
            )
        )
    if status:
        conditions.append(GpsDevice.status == status)

    total = await session.scalar(select(func.count()).select_from(GpsDevice).where(*conditions))
    result = await session.scalars(
        select(GpsDevice)
        .where(*conditions)
        .order_by(GpsDevice.imei)
        .limit(limit)
        .offset(offset)
    )
    return list(result), int(total or 0)


async def get_active_assignment_for_device(
    session: AsyncSession,
    device_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID | None = None,
) -> DeviceAssignment | None:
    conditions = [DeviceAssignment.device_id == device_id, DeviceAssignment.unassigned_at.is_(None)]
    if tenant_id is not None:
        conditions.append(DeviceAssignment.tenant_id == tenant_id)
    return await session.scalar(select(DeviceAssignment).where(*conditions))


async def get_active_assignment_for_vehicle(
    session: AsyncSession,
    vehicle_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID | None = None,
) -> DeviceAssignment | None:
    conditions = [DeviceAssignment.vehicle_id == vehicle_id, DeviceAssignment.unassigned_at.is_(None)]
    if tenant_id is not None:
        conditions.append(DeviceAssignment.tenant_id == tenant_id)
    return await session.scalar(select(DeviceAssignment).where(*conditions))


async def get_active_devices_for_vehicles(
    session: AsyncSession, vehicle_ids: list[uuid.UUID]
) -> dict[uuid.UUID, GpsDevice]:
    if not vehicle_ids:
        return {}
    rows = await session.execute(
        select(DeviceAssignment.vehicle_id, GpsDevice)
        .join(
            GpsDevice,
            (GpsDevice.tenant_id == DeviceAssignment.tenant_id)
            & (GpsDevice.id == DeviceAssignment.device_id),
        )
        .where(
            DeviceAssignment.vehicle_id.in_(vehicle_ids),
            DeviceAssignment.unassigned_at.is_(None),
        )
    )
    return {row[0]: row[1] for row in rows.all()}


async def get_active_vehicles_for_devices(
    session: AsyncSession, device_ids: list[uuid.UUID]
) -> dict[uuid.UUID, tuple[DeviceAssignment, Vehicle, VehicleCategory]]:
    if not device_ids:
        return {}
    rows = await session.execute(
        select(DeviceAssignment, Vehicle, VehicleCategory)
        .join(
            Vehicle,
            (Vehicle.tenant_id == DeviceAssignment.tenant_id)
            & (Vehicle.id == DeviceAssignment.vehicle_id),
        )
        .join(VehicleCategory, VehicleCategory.id == Vehicle.category_id)
        .where(
            DeviceAssignment.device_id.in_(device_ids),
            DeviceAssignment.unassigned_at.is_(None),
        )
    )
    return {row[0].device_id: (row[0], row[1], row[2]) for row in rows.all()}


async def list_assignments_for_device(
    session: AsyncSession,
    device_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID | None = None,
) -> list[tuple[DeviceAssignment, str]]:
    conditions = [DeviceAssignment.device_id == device_id]
    if tenant_id is not None:
        conditions.append(DeviceAssignment.tenant_id == tenant_id)
    rows = await session.execute(
        select(DeviceAssignment, Vehicle.registration_number)
        .join(
            Vehicle,
            (Vehicle.tenant_id == DeviceAssignment.tenant_id)
            & (Vehicle.id == DeviceAssignment.vehicle_id),
        )
        .where(*conditions)
        .order_by(DeviceAssignment.assigned_at.desc())
    )
    return [(row[0], row[1]) for row in rows.all()]


async def list_device_health(
    session: AsyncSession,
    device_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID | None = None,
    limit: int = 20,
) -> list[DeviceHealth]:
    conditions = [DeviceHealth.device_id == device_id]
    if tenant_id is not None:
        conditions.append(DeviceHealth.tenant_id == tenant_id)
    result = await session.scalars(
        select(DeviceHealth)
        .where(*conditions)
        .order_by(DeviceHealth.recorded_at.desc())
        .limit(limit)
    )
    return list(result)
