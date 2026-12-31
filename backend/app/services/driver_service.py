"""Driver management services."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.models.fleet import Driver
from app.repositories import audit as audit_repo
from app.repositories import drivers as repo
from app.repositories import fleet as fleet_repo
from app.schemas.common import Page
from app.schemas.driver import DriverCreate, DriverRead, DriverUpdate


def _driver_snapshot(driver: Driver) -> dict[str, object]:
    return {
        "full_name": driver.full_name,
        "phone": driver.phone,
        "license_number": driver.license_number,
        "license_expiry": driver.license_expiry.isoformat() if driver.license_expiry else None,
        "status": driver.status,
        "notes": driver.notes,
        "vehicle_id": str(driver.vehicle_id) if driver.vehicle_id else None,
    }


def _to_read(driver: Driver, registration_number: str | None = None) -> DriverRead:
    return DriverRead(
        id=driver.id,
        full_name=driver.full_name,
        phone=driver.phone,
        license_number=driver.license_number,
        license_expiry=driver.license_expiry,
        status=driver.status,
        notes=driver.notes,
        vehicle_id=driver.vehicle_id,
        vehicle_registration_number=registration_number,
        created_at=driver.created_at,
        updated_at=driver.updated_at,
    )


async def _registration_for(
    session: AsyncSession, driver: Driver, *, tenant_id: uuid.UUID
) -> str | None:
    if driver.vehicle_id is None:
        return None
    vehicle = await fleet_repo.get_vehicle(
        session, driver.vehicle_id, tenant_id=tenant_id, include_archived=True
    )
    return vehicle.registration_number if vehicle is not None else None


async def list_drivers(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    page: int,
    page_size: int,
    search: str | None,
    status: str | None,
) -> Page[DriverRead]:
    rows, total = await repo.list_drivers(
        session,
        tenant_id=tenant_id,
        search=search,
        status=status,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return Page(
        items=[_to_read(driver, registration) for driver, registration in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_driver(
    session: AsyncSession, *, tenant_id: uuid.UUID, driver_id: uuid.UUID
) -> DriverRead:
    row = await repo.get_driver_with_vehicle(session, tenant_id=tenant_id, driver_id=driver_id)
    if row is None:
        raise api_error(404, "not_found", "Driver not found.")
    driver, registration = row
    return _to_read(driver, registration)


async def create_driver(
    session: AsyncSession,
    payload: DriverCreate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> DriverRead:
    if payload.license_number:
        existing = await repo.get_by_license(
            session, tenant_id=tenant_id, license_number=payload.license_number
        )
        if existing is not None:
            raise api_error(409, "license_exists", "A driver with this license number already exists.")
    driver = Driver(
        tenant_id=tenant_id,
        full_name=payload.full_name.strip(),
        phone=payload.phone.strip() if payload.phone else None,
        license_number=payload.license_number.strip() if payload.license_number else None,
        license_expiry=payload.license_expiry,
        status=payload.status,
        notes=payload.notes.strip() if payload.notes else None,
    )
    session.add(driver)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(409, "license_exists", "A driver with this license number already exists.") from None
    await session.refresh(driver)

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="driver.create",
        resource_type="driver",
        resource_id=str(driver.id),
        after=_driver_snapshot(driver),
        meta=meta,
    )
    return _to_read(driver)


async def update_driver(
    session: AsyncSession,
    driver_id: uuid.UUID,
    payload: DriverUpdate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> DriverRead:
    driver = await repo.get_driver(session, tenant_id=tenant_id, driver_id=driver_id)
    if driver is None:
        raise api_error(404, "not_found", "Driver not found.")
    before = _driver_snapshot(driver)
    changes = payload.model_dump(exclude_unset=True)

    if "full_name" in changes and changes["full_name"] is not None:
        driver.full_name = changes.pop("full_name").strip()
    if "phone" in changes:
        value = changes.pop("phone")
        driver.phone = value.strip() if value else None
    if "license_number" in changes:
        value = changes.pop("license_number")
        new_license = value.strip() if value else None
        if new_license != driver.license_number:
            if new_license is not None:
                conflict = await repo.get_by_license(
                    session, tenant_id=tenant_id, license_number=new_license, exclude_driver_id=driver.id
                )
                if conflict is not None:
                    raise api_error(409, "license_exists", "A driver with this license number already exists.")
            driver.license_number = new_license
    if "license_expiry" in changes:
        driver.license_expiry = changes.pop("license_expiry")
    if "status" in changes and changes["status"] is not None:
        driver.status = changes.pop("status")
    if "notes" in changes:
        value = changes.pop("notes")
        driver.notes = value.strip() if value else None

    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(409, "license_exists", "A driver with this license number already exists.") from None
    await session.refresh(driver)

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="driver.update",
        resource_type="driver",
        resource_id=str(driver.id),
        before=before,
        after=_driver_snapshot(driver),
        meta=meta,
    )
    return _to_read(driver, await _registration_for(session, driver, tenant_id=tenant_id))


async def assign_driver(
    session: AsyncSession,
    driver_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> DriverRead:
    driver = await repo.get_driver(session, tenant_id=tenant_id, driver_id=driver_id)
    if driver is None:
        raise api_error(404, "not_found", "Driver not found.")
    if driver.status != "active":
        raise api_error(
            409, "driver_not_active", "Only active drivers can be assigned to a vehicle."
        )
    vehicle = await fleet_repo.get_vehicle(session, vehicle_id, tenant_id=tenant_id)
    if vehicle is None:
        raise api_error(404, "not_found", "Vehicle not found.")

    if driver.vehicle_id is not None:
        if driver.vehicle_id == vehicle.id:
            return _to_read(driver, vehicle.registration_number)
        current = await fleet_repo.get_vehicle(
            session, driver.vehicle_id, tenant_id=tenant_id, include_archived=True
        )
        raise api_error(
            409,
            "driver_already_assigned",
            "This driver is already assigned to a vehicle. Unassign the driver first.",
            details={
                "vehicle_id": str(driver.vehicle_id),
                "vehicle_registration_number": current.registration_number if current else None,
            },
        )

    driver.vehicle_id = vehicle.id
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(
            409,
            "assignment_conflict",
            "The driver or vehicle could not be assigned.",
        ) from None
    await session.refresh(driver)

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="driver.assign",
        resource_type="driver",
        resource_id=str(driver.id),
        before={"vehicle_id": None},
        after={
            "vehicle_id": str(vehicle.id),
            "vehicle_registration_number": vehicle.registration_number,
        },
        meta=meta,
    )
    return _to_read(driver, vehicle.registration_number)


async def unassign_driver(
    session: AsyncSession,
    driver_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> None:
    driver = await repo.get_driver(session, tenant_id=tenant_id, driver_id=driver_id)
    if driver is None:
        raise api_error(404, "not_found", "Driver not found.")
    if driver.vehicle_id is None:
        raise api_error(404, "not_assigned", "This driver is not assigned to a vehicle.")
    old_vehicle_id = driver.vehicle_id
    vehicle = await fleet_repo.get_vehicle(
        session, old_vehicle_id, tenant_id=tenant_id, include_archived=True
    )
    driver.vehicle_id = None
    await session.flush()

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="driver.unassign",
        resource_type="driver",
        resource_id=str(driver.id),
        before={
            "vehicle_id": str(old_vehicle_id),
            "vehicle_registration_number": vehicle.registration_number if vehicle else None,
        },
        after={"vehicle_id": None},
        meta=meta,
    )


async def archive_driver(
    session: AsyncSession,
    driver_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> None:
    driver = await repo.get_driver(session, tenant_id=tenant_id, driver_id=driver_id)
    if driver is None:
        raise api_error(404, "not_found", "Driver not found.")
    before = _driver_snapshot(driver)
    driver.deleted_at = datetime.now(timezone.utc)
    await session.flush()
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="driver.archive",
        resource_type="driver",
        resource_id=str(driver.id),
        before=before,
        after=None,
        meta=meta,
    )
