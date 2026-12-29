"""Vehicle management services."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.models.fleet import GpsDevice, Vehicle, VehicleCategory
from app.repositories import audit as audit_repo
from app.repositories import fleet as repo
from app.schemas.common import Page
from app.schemas.vehicle import (
    AssignedDeviceSummary,
    VehicleCreate,
    VehicleRead,
    VehicleUpdate,
)

_TEXT_FIELDS = ("manufacturer", "model", "chassis_number", "engine_number")


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _date_iso(value) -> str | None:
    return value.isoformat() if value is not None else None


def _vehicle_snapshot(vehicle: Vehicle) -> dict[str, object]:
    return {
        "registration_number": vehicle.registration_number,
        "category_id": str(vehicle.category_id),
        "manufacturer": vehicle.manufacturer,
        "model": vehicle.model,
        "year": vehicle.year,
        "fuel_type": vehicle.fuel_type,
        "chassis_number": vehicle.chassis_number,
        "engine_number": vehicle.engine_number,
        "registration_expiry": _date_iso(vehicle.registration_expiry),
        "insurance_expiry": _date_iso(vehicle.insurance_expiry),
        "fitness_expiry": _date_iso(vehicle.fitness_expiry),
        "status": vehicle.status,
        "odometer_km": float(vehicle.odometer_km) if vehicle.odometer_km is not None else None,
    }


def _to_read(vehicle: Vehicle, category: VehicleCategory, device: GpsDevice | None) -> VehicleRead:
    assigned_device = (
        AssignedDeviceSummary(
            device_id=device.id,
            imei=device.imei,
            protocol=device.protocol,
            status=device.status,
        )
        if device is not None
        else None
    )
    return VehicleRead(
        id=vehicle.id,
        registration_number=vehicle.registration_number,
        category_code=category.code,
        category_name=category.name,
        manufacturer=vehicle.manufacturer,
        model=vehicle.model,
        year=vehicle.year,
        fuel_type=vehicle.fuel_type,
        chassis_number=vehicle.chassis_number,
        engine_number=vehicle.engine_number,
        registration_expiry=vehicle.registration_expiry,
        insurance_expiry=vehicle.insurance_expiry,
        fitness_expiry=vehicle.fitness_expiry,
        status=vehicle.status,
        odometer_km=vehicle.odometer_km,
        assigned_device=assigned_device,
        created_at=vehicle.created_at,
        updated_at=vehicle.updated_at,
    )


async def _category_or_400(session: AsyncSession, code: str) -> VehicleCategory:
    category = await repo.get_category_by_code(session, code)
    if category is None:
        raise api_error(400, "invalid_category", f"Unknown vehicle category: {code}.")
    return category


async def list_categories(session: AsyncSession) -> list[VehicleCategory]:
    return await repo.list_categories(session)


async def list_vehicles(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    page: int,
    page_size: int,
    search: str | None,
    category: str | None,
    status: str | None,
) -> Page[VehicleRead]:
    category_id: uuid.UUID | None = None
    if category:
        category_id = (await _category_or_400(session, category.strip().lower())).id

    rows, total = await repo.list_vehicles(
        session,
        tenant_id=tenant_id,
        search=search,
        category_id=category_id,
        status=status,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    devices = await repo.get_active_devices_for_vehicles(session, [vehicle.id for vehicle, _ in rows])
    items = [_to_read(vehicle, cat, devices.get(vehicle.id)) for vehicle, cat in rows]
    return Page(items=items, total=total, page=page, page_size=page_size)


async def get_vehicle(session: AsyncSession, vehicle_id: uuid.UUID, *, tenant_id: uuid.UUID) -> VehicleRead:
    row = await repo.get_vehicle_with_category(session, vehicle_id, tenant_id=tenant_id)
    if row is None:
        raise api_error(404, "not_found", "Vehicle not found.")
    vehicle, category = row
    assignment = await repo.get_active_assignment_for_vehicle(session, vehicle.id, tenant_id=tenant_id)
    device = await repo.get_device(session, assignment.device_id, tenant_id=tenant_id) if assignment is not None else None
    return _to_read(vehicle, category, device)


async def create_vehicle(
    session: AsyncSession,
    payload: VehicleCreate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> VehicleRead:
    category = await _category_or_400(session, payload.category)
    existing = await repo.get_vehicle_by_registration(
        session, tenant_id=tenant_id, registration_number=payload.registration_number
    )
    if existing is not None:
        raise api_error(
            409,
            "registration_exists",
            "A vehicle with this registration number already exists.",
        )

    vehicle = Vehicle(
        tenant_id=tenant_id,
        registration_number=payload.registration_number,
        category_id=category.id,
        manufacturer=_clean_text(payload.manufacturer),
        model=_clean_text(payload.model),
        year=payload.year,
        fuel_type=payload.fuel_type,
        chassis_number=_clean_text(payload.chassis_number),
        engine_number=_clean_text(payload.engine_number),
        registration_expiry=payload.registration_expiry,
        insurance_expiry=payload.insurance_expiry,
        fitness_expiry=payload.fitness_expiry,
        status=payload.status,
        odometer_km=payload.odometer_km,
    )
    session.add(vehicle)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(
            409,
            "registration_exists",
            "A vehicle with this registration number already exists.",
        ) from None
    await session.refresh(vehicle)

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="vehicle.create",
        resource_type="vehicle",
        resource_id=str(vehicle.id),
        after={**_vehicle_snapshot(vehicle), "category": category.code},
        meta=meta,
    )
    return _to_read(vehicle, category, None)


async def update_vehicle(
    session: AsyncSession,
    vehicle_id: uuid.UUID,
    payload: VehicleUpdate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> VehicleRead:
    vehicle = await repo.get_vehicle(session, vehicle_id, tenant_id=tenant_id)
    if vehicle is None:
        raise api_error(404, "not_found", "Vehicle not found.")
    category = await repo.get_category_by_id(session, vehicle.category_id)
    if category is None:
        raise api_error(500, "category_missing", "Vehicle category is not configured.")

    before = _vehicle_snapshot(vehicle)
    changes = payload.model_dump(exclude_unset=True)

    if changes.get("category") is not None:
        category = await _category_or_400(session, changes.pop("category"))
        vehicle.category_id = category.id
    else:
        changes.pop("category", None)

    if changes.get("registration_number") is not None:
        new_registration = changes.pop("registration_number")
        if new_registration != vehicle.registration_number:
            conflict = await repo.get_vehicle_by_registration(
                session, tenant_id=tenant_id, registration_number=new_registration, exclude_vehicle_id=vehicle.id
            )
            if conflict is not None:
                raise api_error(
                    409,
                    "registration_exists",
                    "A vehicle with this registration number already exists.",
                )
            vehicle.registration_number = new_registration
    else:
        changes.pop("registration_number", None)

    for field in _TEXT_FIELDS:
        if field in changes:
            setattr(vehicle, field, _clean_text(changes[field]))
    if "fuel_type" in changes:
        vehicle.fuel_type = changes["fuel_type"]
    if changes.get("status") is not None:
        vehicle.status = changes.pop("status")
    else:
        changes.pop("status", None)
    for field in ("year", "registration_expiry", "insurance_expiry", "fitness_expiry", "odometer_km"):
        if field in changes:
            setattr(vehicle, field, changes[field])

    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(
            409,
            "registration_exists",
            "A vehicle with this registration number already exists.",
        ) from None
    await session.refresh(vehicle)

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="vehicle.update",
        resource_type="vehicle",
        resource_id=str(vehicle.id),
        before=before,
        after={**_vehicle_snapshot(vehicle), "category": category.code},
        meta=meta,
    )

    assignment = await repo.get_active_assignment_for_vehicle(session, vehicle.id, tenant_id=tenant_id)
    device = await repo.get_device(session, assignment.device_id, tenant_id=tenant_id) if assignment is not None else None
    return _to_read(vehicle, category, device)


async def archive_vehicle(
    session: AsyncSession,
    vehicle_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> None:
    vehicle = await repo.get_vehicle(session, vehicle_id, tenant_id=tenant_id)
    if vehicle is None:
        raise api_error(404, "not_found", "Vehicle not found.")

    active_assignment = await repo.get_active_assignment_for_vehicle(session, vehicle.id, tenant_id=tenant_id)
    if active_assignment is not None:
        raise api_error(
            409,
            "active_device_assignment",
            "Unassign the GPS device before archiving this vehicle.",
            details={"device_id": str(active_assignment.device_id)},
        )

    before = _vehicle_snapshot(vehicle)
    vehicle.deleted_at = datetime.now(timezone.utc)
    await session.flush()
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="vehicle.archive",
        resource_type="vehicle",
        resource_id=str(vehicle.id),
        before=before,
        after=None,
        meta=meta,
    )
