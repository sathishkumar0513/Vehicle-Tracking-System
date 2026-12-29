"""Traccar position ingestion: map, resolve device, deduplicate and store.

The ingest worker has no tenant context while it reads from Traccar. Device
resolution goes through the owner-defined SQL functions
`app_resolve_device_by_traccar_id` / `app_resolve_device_by_imei` (migration
0003). After resolution the session switches to the mapped tenant and all reads
and writes run under strict tenant RLS.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import and_, case, or_, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import apply_db_context, get_session_factory
from app.core.request_meta import RequestMeta
from app.integrations.traccar.traccar_mappers import (
    InvalidPositionError,
    MappedPosition,
    map_traccar_position,
)
from app.models.fleet import DeviceAssignment, GpsDevice
from app.models.tracking import CurrentPosition, Position
from app.repositories import audit as audit_repo
from app.services import alert_evaluation, trip_service

logger = logging.getLogger(__name__)

MOVE_SPEED_THRESHOLD_KMH = 3.0
_CURRENT_UPDATE_COLUMNS = (
    "vehicle_id",
    "traccar_position_id",
    "fix_time",
    "latitude",
    "longitude",
    "speed",
    "course",
    "ignition",
    "motion",
    "external_power",
    "status",
    "last_received_at",
    "updated_at",
)
_INGEST_META = RequestMeta(ip_address=None, user_agent="traccar-ingest", request_id=None)


@dataclass(frozen=True)
class IngestionResult:
    status: Literal["ingested", "duplicate", "unknown_device", "invalid"]
    tenant_id: uuid.UUID | None = None
    device_id: uuid.UUID | None = None
    position_id: uuid.UUID | None = None
    current_updated: bool = False
    reason: str | None = None


def derive_movement_status(mapped: MappedPosition) -> str:
    """Derive a conservative movement status from reported values only."""
    if mapped.motion is True:
        return "moving"
    if mapped.speed_kmh is not None and mapped.speed_kmh > MOVE_SPEED_THRESHOLD_KMH:
        return "moving"
    if mapped.speed_kmh is not None:
        return "stopped"
    if mapped.motion is False:
        return "stopped"
    if mapped.ignition is False:
        return "stopped"
    return "unknown"


async def _resolve_device(
    session: AsyncSession,
    *,
    traccar_device_id: int | None,
    imei: str | None,
) -> tuple[uuid.UUID, uuid.UUID, str] | None:
    if traccar_device_id is not None:
        row = (
            await session.execute(
                text(
                    "SELECT device_id, tenant_id, device_status "
                    "FROM app_resolve_device_by_traccar_id(:traccar_device_id)"
                ),
                {"traccar_device_id": traccar_device_id},
            )
        ).first()
        if row is not None:
            return row[0], row[1], row[2]
    if imei is not None:
        row = (
            await session.execute(
                text(
                    "SELECT device_id, tenant_id, device_status "
                    "FROM app_resolve_device_by_imei(:imei)"
                ),
                {"imei": imei},
            )
        ).first()
        if row is not None:
            return row[0], row[1], row[2]
    return None


async def _ingest(
    session: AsyncSession, payload: Any, *, now: datetime | None
) -> IngestionResult:
    received_at = now or datetime.now(timezone.utc)
    if received_at.tzinfo is None:
        received_at = received_at.replace(tzinfo=timezone.utc)

    try:
        mapped = map_traccar_position(
            payload,
            now=received_at,
            future_skew_seconds=get_settings().position_future_skew_seconds,
        )
    except InvalidPositionError as exc:
        logger.info("Rejected Traccar position: %s", exc)
        return IngestionResult(status="invalid", reason=str(exc))

    mapping = await _resolve_device(
        session, traccar_device_id=mapped.traccar_device_id, imei=mapped.imei
    )
    if mapping is None:
        logger.warning(
            "Unknown Traccar device: deviceId=%s imei=%s positionId=%s",
            mapped.traccar_device_id,
            mapped.imei,
            mapped.traccar_position_id,
        )
        await audit_repo.add_security_event(
            session,
            event_type="traccar_unknown_device",
            severity="low",
            details={
                "traccar_device_id": mapped.traccar_device_id,
                "imei": mapped.imei,
                "traccar_position_id": mapped.traccar_position_id,
            },
            meta=_INGEST_META,
        )
        return IngestionResult(status="unknown_device", reason="Device is not mapped to a company.")

    device_id, tenant_id, device_status = mapping
    if device_status != "active":
        return IngestionResult(
            status="invalid",
            tenant_id=tenant_id,
            device_id=device_id,
            reason=f"Device status is {device_status}.",
        )

    await apply_db_context(session, tenant_id=tenant_id)
    assignment = await session.scalar(
        select(DeviceAssignment).where(
            DeviceAssignment.device_id == device_id,
            DeviceAssignment.unassigned_at.is_(None),
        )
    )
    vehicle_id = assignment.vehicle_id if assignment is not None else None

    # Previous stored state drives ignition and power transition alerts. The row
    # lock serializes concurrent fixes for the same device, so two fixes cannot
    # both compare against the same old state and create duplicate alerts.
    previous = (
        await session.execute(
            select(
                CurrentPosition.ignition,
                CurrentPosition.external_power,
                CurrentPosition.status,
            )
            .where(
                CurrentPosition.tenant_id == tenant_id,
                CurrentPosition.device_id == device_id,
            )
            .with_for_update()
        )
    ).first()
    previous_ignition = previous[0] if previous is not None else None
    previous_external_power = previous[1] if previous is not None else None
    previous_status = previous[2] if previous is not None else None

    insert_position = (
        pg_insert(Position)
        .values(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            device_id=device_id,
            vehicle_id=vehicle_id,
            traccar_position_id=mapped.traccar_position_id,
            source="traccar",
            fix_time=mapped.fix_time,
            received_at=received_at,
            latitude=mapped.latitude,
            longitude=mapped.longitude,
            speed=mapped.speed_kmh,
            course=mapped.course,
            altitude=mapped.altitude,
            accuracy=mapped.accuracy,
            ignition=mapped.ignition,
            motion=mapped.motion,
            battery_voltage=mapped.battery_voltage,
            external_power=mapped.external_power,
            attributes=mapped.attributes,
            created_at=received_at,
        )
        .on_conflict_do_nothing(
            index_elements=["tenant_id", "device_id", "traccar_position_id", "fix_time"]
        )
        .returning(Position.id)
    )
    position_id = await session.scalar(insert_position)
    if position_id is None:
        return IngestionResult(status="duplicate", tenant_id=tenant_id, device_id=device_id)

    devices = GpsDevice.__table__
    await session.execute(
        update(devices)
        .where(
            devices.c.id == device_id,
            or_(
                devices.c.last_communication_at.is_(None),
                devices.c.last_communication_at < mapped.fix_time,
            ),
        )
        .values(last_communication_at=mapped.fix_time, updated_at=received_at)
    )

    status = derive_movement_status(mapped)
    insert_current = pg_insert(CurrentPosition).values(
        tenant_id=tenant_id,
        device_id=device_id,
        vehicle_id=vehicle_id,
        traccar_position_id=mapped.traccar_position_id,
        fix_time=mapped.fix_time,
        latitude=mapped.latitude,
        longitude=mapped.longitude,
        speed=mapped.speed_kmh,
        course=mapped.course,
        ignition=mapped.ignition,
        motion=mapped.motion,
        external_power=mapped.external_power,
        status=status,
        stopped_since=mapped.fix_time if status == "stopped" else None,
        last_received_at=received_at,
        updated_at=received_at,
    )
    excluded = insert_current.excluded
    current = CurrentPosition.__table__.c
    set_values = {
        column: getattr(excluded, column) for column in _CURRENT_UPDATE_COLUMNS
    }
    # Keep the start of the current stop run across consecutive stopped fixes.
    set_values["stopped_since"] = case(
        (
            excluded.status == "stopped",
            case(
                (
                    and_(
                        current.status == "stopped",
                        current.stopped_since.is_not(None),
                    ),
                    current.stopped_since,
                ),
                else_=excluded.fix_time,
            ),
        ),
        else_=None,
    )
    upsert_current = insert_current.on_conflict_do_update(
        index_elements=["tenant_id", "device_id"],
        set_=set_values,
        where=current.fix_time < excluded.fix_time,
    ).returning(current.device_id)
    updated_device_id = await session.scalar(upsert_current)
    current_updated = updated_device_id is not None

    # A position counts as an emergency when Traccar reports an SOS alarm or an
    # explicit emergency flag in its attributes.
    is_emergency = (
        mapped.attributes.get("alarm") == "sos"
        or mapped.attributes.get("emergency") is True
        or mapped.attributes.get("sos") is True
    )

    # A device is considered back online when its previous stored status was
    # offline (an offline episode) or the position explicitly reports an online
    # connection-restored state.
    is_device_online = (
        previous_status == "offline"
        or mapped.attributes.get("alarm") in {"deviceOnline", "device_online", "online"}
        or mapped.attributes.get("device_online") is True
        or mapped.attributes.get("deviceOnline") is True
        or mapped.attributes.get("online") is True
    )

    # Only newer fixes of an assigned device feed trip detection and alert
    # evaluation, so trip points stay in time order and unassigned fixes are not
    # attributed.
    if current_updated and vehicle_id is not None:
        await trip_service.process_position(
            session,
            tenant_id=tenant_id,
            vehicle_id=vehicle_id,
            device_id=device_id,
            position_id=position_id,
            fix_time=mapped.fix_time,
            latitude=mapped.latitude,
            longitude=mapped.longitude,
            speed_kmh=mapped.speed_kmh,
            ignition=mapped.ignition,
            motion=mapped.motion,
        )
        # A savepoint keeps the position and trip even if alert evaluation fails.
        try:
            async with session.begin_nested():
                await alert_evaluation.evaluate_position_alerts(
                    session,
                    tenant_id=tenant_id,
                    vehicle_id=vehicle_id,
                    device_id=device_id,
                    position_id=position_id,
                    fix_time=mapped.fix_time,
                    speed_kmh=mapped.speed_kmh,
                    previous_ignition=previous_ignition,
                    ignition=mapped.ignition,
                    previous_external_power=previous_external_power,
                    external_power=mapped.external_power,
                    emergency=is_emergency,
                    device_online=is_device_online,
                )
                await alert_evaluation.evaluate_geofence_alerts(
                    session,
                    tenant_id=tenant_id,
                    vehicle_id=vehicle_id,
                    device_id=device_id,
                    position_id=position_id,
                    fix_time=mapped.fix_time,
                    latitude=mapped.latitude,
                    longitude=mapped.longitude,
                )
        except Exception:
            logger.exception("Alert evaluation failed for device %s", device_id)

    return IngestionResult(
        status="ingested",
        tenant_id=tenant_id,
        device_id=device_id,
        position_id=position_id,
        current_updated=current_updated,
    )


async def ingest_traccar_position(
    payload: Any, *, now: datetime | None = None
) -> IngestionResult:
    """Ingest one raw Traccar position in its own session and transaction."""
    async with get_session_factory()() as session:
        try:
            result = await _ingest(session, payload, now=now)
            await session.commit()
            return result
        except Exception:
            await session.rollback()
            raise
