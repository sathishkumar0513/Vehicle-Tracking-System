"""GPS device registration, assignment and health services."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.integrations.traccar.traccar_client import TraccarClient, TraccarError
from app.integrations.traccar.traccar_devices import ensure_device
from app.integrations.traccar.traccar_mappers import TraccarMappingError
from app.models.fleet import DeviceAssignment, GpsDevice, Vehicle, VehicleCategory
from app.models.tracking import CurrentPosition
from app.repositories import audit as audit_repo
from app.repositories import fleet as repo
from app.services import trip_service
from app.schemas.common import Page
from app.schemas.device import (
    AssignedVehicleSummary,
    DeviceAssignmentRead,
    DeviceCreate,
    DeviceHealthRead,
    DeviceHealthResponse,
    DeviceRead,
    DeviceUpdate,
)

_TEXT_FIELDS = ("manufacturer", "model", "firmware_version", "sim_number", "sim_operator", "apn")


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


async def _ensure_traccar_device(
    traccar_client: TraccarClient | None, *, imei: str
) -> int | None:
    """Create or link the Traccar device for an IMEI. Returns None when disabled."""
    if traccar_client is None:
        return None
    try:
        traccar_device = await ensure_device(
            traccar_client, imei=imei, name=f"SAJO {imei}"
        )
    except (TraccarError, TraccarMappingError):
        raise api_error(
            502,
            "traccar_error",
            "Could not register the device with the GPS server. Try again later.",
        ) from None
    return traccar_device.id


def _device_snapshot(device: GpsDevice) -> dict[str, object]:
    return {
        "imei": device.imei,
        "protocol": device.protocol,
        "manufacturer": device.manufacturer,
        "model": device.model,
        "firmware_version": device.firmware_version,
        "sim_number": device.sim_number,
        "sim_operator": device.sim_operator,
        "apn": device.apn,
        "status": device.status,
    }


def _to_read(
    device: GpsDevice,
    assignment: DeviceAssignment | None = None,
    vehicle: Vehicle | None = None,
    category: VehicleCategory | None = None,
) -> DeviceRead:
    assigned_vehicle = None
    if assignment is not None and vehicle is not None and category is not None:
        assigned_vehicle = AssignedVehicleSummary(
            vehicle_id=vehicle.id,
            registration_number=vehicle.registration_number,
            category_code=category.code,
        )
    return DeviceRead(
        id=device.id,
        imei=device.imei,
        protocol=device.protocol,
        manufacturer=device.manufacturer,
        model=device.model,
        firmware_version=device.firmware_version,
        sim_number=device.sim_number,
        sim_operator=device.sim_operator,
        apn=device.apn,
        status=device.status,
        last_communication_at=device.last_communication_at,
        traccar_registered=device.traccar_device_id is not None,
        assigned_vehicle=assigned_vehicle,
        assigned_at=assignment.assigned_at if assignment is not None else None,
        created_at=device.created_at,
        updated_at=device.updated_at,
    )


async def list_devices(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    page: int,
    page_size: int,
    search: str | None,
    status: str | None,
) -> Page[DeviceRead]:
    devices, total = await repo.list_devices(
        session,
        tenant_id=tenant_id,
        search=search,
        status=status,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    active = await repo.get_active_vehicles_for_devices(session, [device.id for device in devices])
    items: list[DeviceRead] = []
    for device in devices:
        assignment, vehicle, category = active.get(device.id, (None, None, None))
        items.append(_to_read(device, assignment, vehicle, category))
    return Page(items=items, total=total, page=page, page_size=page_size)


async def get_device(session: AsyncSession, device_id: uuid.UUID, *, tenant_id: uuid.UUID) -> DeviceRead:
    device = await repo.get_device(session, device_id, tenant_id=tenant_id)
    if device is None:
        raise api_error(404, "not_found", "GPS device not found.")
    active = await repo.get_active_vehicles_for_devices(session, [device.id])
    assignment, vehicle, category = active.get(device.id, (None, None, None))
    return _to_read(device, assignment, vehicle, category)


async def register_device(
    session: AsyncSession,
    payload: DeviceCreate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
    traccar_client: TraccarClient | None = None,
) -> DeviceRead:
    existing = await repo.get_device_by_imei(session, payload.imei, tenant_id=tenant_id)
    if existing is not None:
        raise api_error(
            409, "imei_exists", "A GPS device with this IMEI is already registered."
        )

    # Register in Traccar first. If Traccar fails, no local device is stored.
    # If the local insert then fails, a later registration links the existing
    # Traccar device by IMEI (see ensure_device).
    traccar_device_id = await _ensure_traccar_device(traccar_client, imei=payload.imei)

    device = GpsDevice(
        tenant_id=tenant_id,
        imei=payload.imei,
        protocol=payload.protocol,
        manufacturer=_clean_text(payload.manufacturer),
        model=_clean_text(payload.model),
        firmware_version=_clean_text(payload.firmware_version),
        sim_number=_clean_text(payload.sim_number),
        sim_operator=_clean_text(payload.sim_operator),
        apn=_clean_text(payload.apn),
        status=payload.status,
        traccar_device_id=traccar_device_id,
    )
    session.add(device)
    try:
        await session.flush()
    except IntegrityError:
        # Another tenant may hold this IMEI; RLS hides that row from the pre-check.
        await session.rollback()
        raise api_error(
            409, "imei_exists", "A GPS device with this IMEI is already registered."
        ) from None
    await session.refresh(device)

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="device.create",
        resource_type="device",
        resource_id=str(device.id),
        after=_device_snapshot(device),
        meta=meta,
    )
    return _to_read(device)


async def sync_device_to_traccar(
    session: AsyncSession,
    device_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
    traccar_client: TraccarClient | None,
) -> DeviceRead:
    """Link an existing local device to Traccar (create or reuse by IMEI)."""
    if traccar_client is None:
        raise api_error(
            503,
            "traccar_disabled",
            "Traccar integration is not enabled on this server.",
        )
    device = await repo.get_device(session, device_id, tenant_id=tenant_id)
    if device is None:
        raise api_error(404, "not_found", "GPS device not found.")

    active = await repo.get_active_vehicles_for_devices(session, [device.id])
    assignment, vehicle, category = active.get(device.id, (None, None, None))
    if device.traccar_device_id is not None:
        return _to_read(device, assignment, vehicle, category)

    traccar_device_id = await _ensure_traccar_device(traccar_client, imei=device.imei)
    device.traccar_device_id = traccar_device_id
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(
            409,
            "traccar_device_conflict",
            "This Traccar device is already linked to another GPS device.",
        ) from None
    await session.refresh(device)

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="device.traccar_sync",
        resource_type="device",
        resource_id=str(device.id),
        after={"traccar_device_id": traccar_device_id, "imei": device.imei},
        meta=meta,
    )
    return _to_read(device, assignment, vehicle, category)


async def update_device(
    session: AsyncSession,
    device_id: uuid.UUID,
    payload: DeviceUpdate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> DeviceRead:
    device = await repo.get_device(session, device_id, tenant_id=tenant_id)
    if device is None:
        raise api_error(404, "not_found", "GPS device not found.")
    before = _device_snapshot(device)
    changes = payload.model_dump(exclude_unset=True)

    if changes.get("protocol") is not None:
        device.protocol = changes.pop("protocol")
    else:
        changes.pop("protocol", None)
    if changes.get("status") is not None:
        device.status = changes.pop("status")
    else:
        changes.pop("status", None)
    for field in _TEXT_FIELDS:
        if field in changes:
            setattr(device, field, _clean_text(changes[field]))

    await session.flush()
    await session.refresh(device)
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="device.update",
        resource_type="device",
        resource_id=str(device.id),
        before=before,
        after=_device_snapshot(device),
        meta=meta,
    )

    active = await repo.get_active_vehicles_for_devices(session, [device.id])
    assignment, vehicle, category = active.get(device.id, (None, None, None))
    return _to_read(device, assignment, vehicle, category)


async def assign_device(
    session: AsyncSession,
    device_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> DeviceRead:
    device = await repo.get_device(session, device_id, tenant_id=tenant_id)
    if device is None:
        raise api_error(404, "not_found", "GPS device not found.")
    if device.status != "active":
        raise api_error(
            409, "device_not_active", "Only active devices can be assigned to a vehicle."
        )
    vehicle = await repo.get_vehicle(session, vehicle_id, tenant_id=tenant_id)
    if vehicle is None:
        raise api_error(404, "not_found", "Vehicle not found.")

    existing_for_device = await repo.get_active_assignment_for_device(session, device.id, tenant_id=tenant_id)
    if existing_for_device is not None:
        raise api_error(
            409,
            "device_already_assigned",
            "This device is already assigned to a vehicle.",
            details={"vehicle_id": str(existing_for_device.vehicle_id)},
        )
    existing_for_vehicle = await repo.get_active_assignment_for_vehicle(session, vehicle.id, tenant_id=tenant_id)
    if existing_for_vehicle is not None:
        raise api_error(
            409,
            "vehicle_has_device",
            "This vehicle already has an assigned GPS device.",
            details={"device_id": str(existing_for_vehicle.device_id)},
        )

    assignment = DeviceAssignment(
        tenant_id=tenant_id,
        device_id=device.id,
        vehicle_id=vehicle.id,
        assigned_at=datetime.now(timezone.utc),
        assigned_by=actor_user_id,
    )
    session.add(assignment)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(
            409,
            "assignment_conflict",
            "The device or vehicle was assigned by another request.",
        ) from None
    await session.refresh(assignment)

    # The device's latest position now belongs to the newly assigned vehicle.
    current_positions = CurrentPosition.__table__
    await session.execute(
        update(current_positions)
        .where(current_positions.c.device_id == device.id)
        .values(vehicle_id=vehicle.id, updated_at=datetime.now(timezone.utc))
    )

    category = await repo.get_category_by_id(session, vehicle.category_id)
    if category is None:
        raise api_error(500, "category_missing", "Vehicle category is not configured.")

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="device.assign",
        resource_type="device",
        resource_id=str(device.id),
        after={
            "assignment_id": str(assignment.id),
            "vehicle_id": str(vehicle.id),
            "vehicle_registration_number": vehicle.registration_number,
        },
        meta=meta,
    )
    return _to_read(device, assignment, vehicle, category)


async def unassign_device(
    session: AsyncSession,
    device_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> None:
    device = await repo.get_device(session, device_id, tenant_id=tenant_id)
    if device is None:
        raise api_error(404, "not_found", "GPS device not found.")
    assignment = await repo.get_active_assignment_for_device(session, device.id, tenant_id=tenant_id)
    if assignment is None:
        raise api_error(404, "not_assigned", "This device is not assigned to a vehicle.")

    vehicle = await repo.get_vehicle(session, assignment.vehicle_id, tenant_id=tenant_id, include_archived=True)
    now = datetime.now(timezone.utc)
    assignment.unassigned_at = now
    assignment.unassigned_by = actor_user_id
    await session.flush()

    # The vehicle has no device anymore, so its ongoing trip must end here.
    await trip_service.close_ongoing_trip_for_vehicle(
        session, tenant_id=tenant_id, vehicle_id=assignment.vehicle_id
    )

    # The device's latest position no longer belongs to a vehicle.
    current_positions = CurrentPosition.__table__
    await session.execute(
        update(current_positions)
        .where(current_positions.c.device_id == device.id)
        .values(vehicle_id=None, updated_at=now)
    )

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="device.unassign",
        resource_type="device",
        resource_id=str(device.id),
        before={
            "assignment_id": str(assignment.id),
            "vehicle_id": str(assignment.vehicle_id),
            "vehicle_registration_number": vehicle.registration_number if vehicle else None,
        },
        after={"unassigned_at": now.isoformat()},
        meta=meta,
    )


async def list_assignments(
    session: AsyncSession, device_id: uuid.UUID, *, tenant_id: uuid.UUID
) -> list[DeviceAssignmentRead]:
    device = await repo.get_device(session, device_id, tenant_id=tenant_id)
    if device is None:
        raise api_error(404, "not_found", "GPS device not found.")
    rows = await repo.list_assignments_for_device(session, device.id, tenant_id=tenant_id)
    return [
        DeviceAssignmentRead(
            id=assignment.id,
            device_id=assignment.device_id,
            vehicle_id=assignment.vehicle_id,
            vehicle_registration_number=registration,
            assigned_at=assignment.assigned_at,
            unassigned_at=assignment.unassigned_at,
            assigned_by=assignment.assigned_by,
            unassigned_by=assignment.unassigned_by,
            is_active=assignment.unassigned_at is None,
            note=assignment.note,
        )
        for assignment, registration in rows
    ]


async def get_health(session: AsyncSession, device_id: uuid.UUID, *, tenant_id: uuid.UUID) -> DeviceHealthResponse:
    device = await repo.get_device(session, device_id, tenant_id=tenant_id)
    if device is None:
        raise api_error(404, "not_found", "GPS device not found.")
    rows = await repo.list_device_health(session, device.id, tenant_id=tenant_id, limit=20)
    recent = [DeviceHealthRead.model_validate(row) for row in rows]
    return DeviceHealthResponse(latest=recent[0] if recent else None, recent=recent)
