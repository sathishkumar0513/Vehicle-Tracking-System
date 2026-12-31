"""Trip detection and tenant-scoped trip reads.

Trip detection runs inside the ingestion transaction for each newer fix of an
assigned device. State between fixes is kept in `trips.detection_meta`, so no
extra process or cache is needed.

Defaults (fixed in code for Phase 1; per-company settings are pending):
- Start: ignition ON, or speed above 3 km/h, or reported motion.
- End: ignition OFF, or stationary (speed at or below 1 km/h or motion false)
  for 5 minutes.
- GPS gap: fix gap above 5 minutes, or straight-line distance implying more
  than 200 km/h. A gap closes the trip and the next qualifying fix starts a
  new trip. No distance is added across the gap.
- Minimum distance: trips under 0.2 km are stored with status `invalid`.
- Moving time: an interval counts as moving when the previous fix speed was
  above 3 km/h; all other intervals count as stoppage.
- Average speed: distance divided by moving time. Max speed: highest reported
  fix speed.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.models.fleet import Driver
from app.models.trips import Trip, TripEvent, TripPoint
from app.repositories import audit as audit_repo
from app.repositories import drivers as drivers_repo
from app.repositories import fleet as fleet_repo
from app.repositories import trips as repo
from app.schemas.common import Page
from app.schemas.trip import (
    TRIP_STATUSES,
    TripAssignRequest,
    TripCreate,
    TripDetailRead,
    TripEventRead,
    TripPointRead,
    TripRead,
)

EARTH_RADIUS_KM = 6371.0088
START_SPEED_KMH = 3.0
STATIONARY_SPEED_KMH = 1.0
STOP_SECONDS = 300
GPS_GAP_SECONDS = 300
IMPOSSIBLE_SPEED_KMH = 200.0
MIN_TRIP_DISTANCE_KM = 0.2

_LAST_FIX = "last_fix_time"
_LAST_LAT = "last_latitude"
_LAST_LON = "last_longitude"
_LAST_SPEED = "last_speed_kmh"
_LAST_POSITION = "last_position_id"
_STATIONARY_SINCE = "stationary_since"
_CLOSED_REASON = "closed_reason"


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in kilometres between two coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def _iso(moment: datetime) -> str:
    return _utc(moment).isoformat().replace("+00:00", "Z")


def _parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _maybe_uuid(value: Any) -> uuid.UUID | None:
    if value is None:
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError):
        return None


async def _add_event(
    session: AsyncSession,
    trip: Trip,
    *,
    event_type: str,
    occurred_at: datetime,
    position_id: uuid.UUID | None,
    details: dict[str, Any],
) -> None:
    session.add(
        TripEvent(
            tenant_id=trip.tenant_id,
            trip_id=trip.id,
            event_type=event_type,
            occurred_at=occurred_at,
            position_id=position_id,
            details=details,
        )
    )


async def _close_trip(
    session: AsyncSession,
    trip: Trip,
    *,
    end_time: datetime,
    end_position_id: uuid.UUID | None,
    reason: str,
    updated_at: datetime,
) -> None:
    end = _utc(end_time)
    start = _utc(trip.start_time)
    duration = max(0, int(round((end - start).total_seconds())))
    distance = round(float(trip.distance_km or 0.0), 3)
    moving = int(trip.moving_seconds or 0)
    stoppage = int(trip.stoppage_seconds or 0)

    trip.distance_km = distance
    trip.duration_seconds = duration
    trip.moving_seconds = moving
    trip.stoppage_seconds = stoppage
    trip.avg_speed_kmh = round(distance / (moving / 3600.0), 2) if moving > 0 else None
    trip.max_speed_kmh = (
        round(float(trip.max_speed_kmh), 2) if trip.max_speed_kmh is not None else None
    )
    trip.status = "completed" if distance >= MIN_TRIP_DISTANCE_KM else "invalid"
    trip.end_time = end
    trip.end_position_id = end_position_id
    meta = dict(trip.detection_meta or {})
    meta[_CLOSED_REASON] = reason
    trip.detection_meta = meta
    trip.updated_at = updated_at

    await _add_event(
        session,
        trip,
        event_type="end",
        occurred_at=end,
        position_id=end_position_id,
        details={"reason": reason},
    )
    await session.flush()


async def process_position(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    device_id: uuid.UUID,
    position_id: uuid.UUID,
    fix_time: datetime,
    latitude: float,
    longitude: float,
    speed_kmh: float | None,
    ignition: bool | None,
    motion: bool | None,
) -> str:
    """Apply one newer position fix to the vehicle's trip state.

    Returns a short action name for callers and tests: started, updated,
    closed, gap_closed, ignored or none.
    """
    fix_time = _utc(fix_time)
    now = datetime.now(timezone.utc)
    ongoing = await repo.get_ongoing_trip(
        session, tenant_id=tenant_id, vehicle_id=vehicle_id
    )
    action = "none"

    if ongoing is not None:
        meta = dict(ongoing.detection_meta or {})
        last_fix_raw = meta.get(_LAST_FIX)
        if last_fix_raw is None:
            return "ignored"
        last_fix = _parse_dt(str(last_fix_raw))
        delta = (fix_time - last_fix).total_seconds()
        if delta <= 0:
            return "ignored"
        last_lat = float(meta[_LAST_LAT])
        last_lon = float(meta[_LAST_LON])
        segment_km = haversine_km(last_lat, last_lon, latitude, longitude)
        implied_speed = segment_km / (delta / 3600.0)

        if delta > GPS_GAP_SECONDS or implied_speed > IMPOSSIBLE_SPEED_KMH:
            await _close_trip(
                session,
                ongoing,
                end_time=last_fix,
                end_position_id=_maybe_uuid(meta.get(_LAST_POSITION)),
                reason="gps_gap",
                updated_at=now,
            )
            await _add_event(
                session,
                ongoing,
                event_type="gps_gap",
                occurred_at=fix_time,
                position_id=position_id,
                details={
                    "gap_seconds": int(round(delta)),
                    "implied_speed_kmh": round(implied_speed, 1),
                    "previous_fix_time": _iso(last_fix),
                },
            )
            await session.flush()
            ongoing = None
            action = "gap_closed"
        else:
            sequence = await repo.next_trip_point_sequence(session, trip_id=ongoing.id)
            session.add(
                TripPoint(
                    tenant_id=tenant_id,
                    trip_id=ongoing.id,
                    position_id=position_id,
                    sequence=sequence,
                    fix_time=fix_time,
                    latitude=latitude,
                    longitude=longitude,
                    speed=speed_kmh,
                    ignition=ignition,
                )
            )
            seconds = int(round(delta))
            previous_speed = meta.get(_LAST_SPEED)
            if previous_speed is not None and float(previous_speed) > START_SPEED_KMH:
                ongoing.moving_seconds = int(ongoing.moving_seconds or 0) + seconds
            else:
                ongoing.stoppage_seconds = int(ongoing.stoppage_seconds or 0) + seconds
            ongoing.distance_km = round(float(ongoing.distance_km or 0.0) + segment_km, 6)
            if speed_kmh is not None:
                if ongoing.max_speed_kmh is None:
                    ongoing.max_speed_kmh = speed_kmh
                else:
                    ongoing.max_speed_kmh = max(float(ongoing.max_speed_kmh), speed_kmh)

            stationary_now = (
                speed_kmh is not None and speed_kmh <= STATIONARY_SPEED_KMH
            ) or motion is False
            stationary_since_value = meta.get(_STATIONARY_SINCE)
            if stationary_now:
                if stationary_since_value is None:
                    stationary_since_value = _iso(fix_time)
            else:
                stationary_since_value = None

            meta.update(
                {
                    _LAST_FIX: _iso(fix_time),
                    _LAST_LAT: latitude,
                    _LAST_LON: longitude,
                    _LAST_SPEED: speed_kmh,
                    _LAST_POSITION: str(position_id),
                    _STATIONARY_SINCE: stationary_since_value,
                }
            )
            ongoing.detection_meta = meta
            ongoing.updated_at = now

            close_reason: str | None = None
            if ignition is False:
                close_reason = "ignition_off"
            elif stationary_now and stationary_since_value is not None:
                stationary_since = _parse_dt(stationary_since_value)
                if (fix_time - stationary_since).total_seconds() >= STOP_SECONDS:
                    close_reason = "stopped"

            if close_reason is not None:
                await _close_trip(
                    session,
                    ongoing,
                    end_time=fix_time,
                    end_position_id=position_id,
                    reason=close_reason,
                    updated_at=now,
                )
                action = "closed"
            else:
                await session.flush()
                action = "updated"

    if ongoing is None:
        moving = (speed_kmh is not None and speed_kmh > START_SPEED_KMH) or motion is True
        if ignition is True or moving:
            trip = Trip(
                tenant_id=tenant_id,
                vehicle_id=vehicle_id,
                device_id=device_id,
                status="ongoing",
                start_time=fix_time,
                start_position_id=position_id,
                distance_km=0.0,
                moving_seconds=0,
                stoppage_seconds=0,
                max_speed_kmh=speed_kmh,
                detection_meta={
                    _LAST_FIX: _iso(fix_time),
                    _LAST_LAT: latitude,
                    _LAST_LON: longitude,
                    _LAST_SPEED: speed_kmh,
                    _LAST_POSITION: str(position_id),
                    _STATIONARY_SINCE: None,
                },
                created_at=now,
                updated_at=now,
            )
            session.add(trip)
            await session.flush()
            session.add(
                TripPoint(
                    tenant_id=tenant_id,
                    trip_id=trip.id,
                    position_id=position_id,
                    sequence=1,
                    fix_time=fix_time,
                    latitude=latitude,
                    longitude=longitude,
                    speed=speed_kmh,
                    ignition=ignition,
                )
            )
            await _add_event(
                session,
                trip,
                event_type="start",
                occurred_at=fix_time,
                position_id=position_id,
                details={},
            )
            await session.flush()
            return "started"
    return action


async def close_ongoing_trip_for_vehicle(
    session: AsyncSession, *, tenant_id: uuid.UUID, vehicle_id: uuid.UUID
) -> bool:
    """Close an ongoing trip when its device is unassigned from the vehicle."""
    trip = await repo.get_ongoing_trip(session, tenant_id=tenant_id, vehicle_id=vehicle_id)
    if trip is None:
        return False
    meta = dict(trip.detection_meta or {})
    last_fix_raw = meta.get(_LAST_FIX)
    end_time = _parse_dt(str(last_fix_raw)) if last_fix_raw else _utc(trip.start_time)
    end_position_id = _maybe_uuid(meta.get(_LAST_POSITION)) or trip.start_position_id
    await _close_trip(
        session,
        trip,
        end_time=end_time,
        end_position_id=end_position_id,
        reason="device_unassigned",
        updated_at=datetime.now(timezone.utc),
    )
    return True


def _to_trip_read(trip: Trip, vehicle, driver_name: str | None = None) -> TripRead:
    return TripRead(
        id=trip.id,
        vehicle_id=trip.vehicle_id,
        registration_number=vehicle.registration_number,
        device_id=trip.device_id,
        driver_id=trip.driver_id,
        driver_name=driver_name,
        status=trip.status,
        start_time=trip.start_time,
        end_time=trip.end_time,
        start_position_id=trip.start_position_id,
        end_position_id=trip.end_position_id,
        start_address=trip.start_address,
        end_address=trip.end_address,
        distance_km=round(float(trip.distance_km or 0.0), 3),
        duration_seconds=trip.duration_seconds,
        moving_seconds=trip.moving_seconds,
        stoppage_seconds=trip.stoppage_seconds,
        avg_speed_kmh=(
            round(float(trip.avg_speed_kmh), 2) if trip.avg_speed_kmh is not None else None
        ),
        max_speed_kmh=(
            round(float(trip.max_speed_kmh), 2) if trip.max_speed_kmh is not None else None
        ),
        created_at=trip.created_at,
        updated_at=trip.updated_at,
    )


async def list_trips(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID | None,
    status: str | None,
    from_time: datetime | None,
    to_time: datetime | None,
    page: int,
    page_size: int,
) -> Page[TripRead]:
    status_value: str | None = None
    if status is not None:
        status_value = status.strip().lower()
        if status_value not in TRIP_STATUSES:
            raise api_error(
                400,
                "invalid_status",
                f"Status must be one of: {', '.join(TRIP_STATUSES)}.",
            )
    if (
        vehicle_id is not None
        and await fleet_repo.get_vehicle(session, vehicle_id, tenant_id=tenant_id, include_archived=True) is None
    ):
        raise api_error(404, "not_found", "Vehicle not found.")
    start = _utc(from_time) if from_time is not None else None
    end = _utc(to_time) if to_time is not None else None
    if start is not None and end is not None and end <= start:
        raise api_error(400, "invalid_time_range", "`to` must be later than `from`.")

    rows, total = await repo.list_trips(
        session,
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        status=status_value,
        from_time=start,
        to_time=end,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return Page(
        items=[_to_trip_read(trip, vehicle, driver_name) for trip, vehicle, driver_name in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


async def _active_driver(
    session: AsyncSession, driver_id: uuid.UUID, *, tenant_id: uuid.UUID
) -> Driver:
    driver = await drivers_repo.get_driver(session, tenant_id=tenant_id, driver_id=driver_id)
    if driver is None:
        raise api_error(404, "not_found", "Driver not found.")
    if driver.status != "active":
        raise api_error(
            409,
            "driver_not_active",
            "Only active drivers can be assigned to a trip.",
        )
    return driver


async def create_manual_trip(
    session: AsyncSession,
    payload: TripCreate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> TripRead:
    """Create a completed manual trip record with optional driver and vehicle."""
    vehicle = await fleet_repo.get_vehicle(session, payload.vehicle_id, tenant_id=tenant_id)
    if vehicle is None:
        raise api_error(404, "not_found", "Vehicle not found.")
    driver: Driver | None = None
    if payload.driver_id is not None:
        driver = await _active_driver(session, payload.driver_id, tenant_id=tenant_id)

    start_time = _utc(payload.start_time)
    end_time = _utc(payload.end_time)
    if end_time <= start_time:
        raise api_error(400, "invalid_time_range", "End time must be later than start time.")
    now = datetime.now(timezone.utc)
    trip = Trip(
        tenant_id=tenant_id,
        vehicle_id=vehicle.id,
        device_id=None,
        driver_id=driver.id if driver is not None else None,
        status="completed",
        start_time=start_time,
        end_time=end_time,
        distance_km=0.0,
        duration_seconds=int(round((end_time - start_time).total_seconds())),
        moving_seconds=0,
        stoppage_seconds=0,
        detection_meta={"manual": True},
        created_at=now,
        updated_at=now,
    )
    session.add(trip)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(
            409, "trip_conflict", "The manual trip could not be created."
        ) from None
    await session.refresh(trip)

    await _add_event(
        session,
        trip,
        event_type="start",
        occurred_at=start_time,
        position_id=None,
        details={"source": "manual"},
    )
    await _add_event(
        session,
        trip,
        event_type="end",
        occurred_at=end_time,
        position_id=None,
        details={"source": "manual"},
    )
    await session.flush()

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="trip.create_manual",
        resource_type="trip",
        resource_id=str(trip.id),
        after={
            "vehicle_id": str(vehicle.id),
            "vehicle_registration_number": vehicle.registration_number,
            "driver_id": str(driver.id) if driver is not None else None,
            "driver_name": driver.full_name if driver is not None else None,
            "start_time": start_time.isoformat(),
            "end_time": end_time.isoformat(),
            "status": trip.status,
        },
        meta=meta,
    )
    return _to_trip_read(trip, vehicle, driver.full_name if driver is not None else None)


async def assign_trip(
    session: AsyncSession,
    trip_id: uuid.UUID,
    payload: TripAssignRequest,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> TripRead:
    """Assign a driver and/or vehicle to an existing trip."""
    row = await repo.get_trip_with_vehicle(session, trip_id=trip_id, tenant_id=tenant_id)
    if row is None:
        raise api_error(404, "not_found", "Trip not found.")
    trip, vehicle, driver_name = row
    before = {
        "vehicle_id": str(trip.vehicle_id),
        "driver_id": str(trip.driver_id) if trip.driver_id else None,
    }
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise api_error(400, "no_changes", "Provide a driver or a vehicle to assign.")

    if "vehicle_id" in changes:
        new_vehicle = await fleet_repo.get_vehicle(
            session, changes.pop("vehicle_id"), tenant_id=tenant_id
        )
        if new_vehicle is None:
            raise api_error(404, "not_found", "Vehicle not found.")
        if new_vehicle.id != trip.vehicle_id:
            if trip.status == "ongoing":
                other = await repo.get_ongoing_trip(
                    session, tenant_id=tenant_id, vehicle_id=new_vehicle.id
                )
                if other is not None and other.id != trip.id:
                    raise api_error(
                        409,
                        "vehicle_has_ongoing_trip",
                        "This vehicle already has an ongoing trip.",
                    )
            trip.vehicle_id = new_vehicle.id
            vehicle = new_vehicle

    if "driver_id" in changes:
        new_driver_id = changes.pop("driver_id")
        if new_driver_id is None:
            trip.driver_id = None
            driver_name = None
        else:
            driver = await _active_driver(session, new_driver_id, tenant_id=tenant_id)
            trip.driver_id = driver.id
            driver_name = driver.full_name

    now = datetime.now(timezone.utc)
    trip.updated_at = now
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(
            409,
            "vehicle_has_ongoing_trip",
            "This vehicle already has an ongoing trip.",
        ) from None
    await session.refresh(trip)

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="trip.assign",
        resource_type="trip",
        resource_id=str(trip.id),
        before=before,
        after={
            "vehicle_id": str(vehicle.id),
            "vehicle_registration_number": vehicle.registration_number,
            "driver_id": str(trip.driver_id) if trip.driver_id else None,
            "driver_name": driver_name,
        },
        meta=meta,
    )
    return _to_trip_read(trip, vehicle, driver_name)


async def get_trip_detail(session: AsyncSession, *, trip_id: uuid.UUID, tenant_id: uuid.UUID) -> TripDetailRead:
    row = await repo.get_trip_with_vehicle(session, trip_id=trip_id, tenant_id=tenant_id)
    if row is None:
        raise api_error(404, "not_found", "Trip not found.")
    trip, vehicle, driver_name = row
    points = await repo.list_trip_points(session, trip_id=trip.id, tenant_id=tenant_id)
    events = await repo.list_trip_events(session, trip_id=trip.id, tenant_id=tenant_id)
    base = _to_trip_read(trip, vehicle, driver_name)
    return TripDetailRead(
        **base.model_dump(),
        points=[
            TripPointRead(
                id=point.id,
                sequence=point.sequence,
                position_id=point.position_id,
                fix_time=point.fix_time,
                latitude=point.latitude,
                longitude=point.longitude,
                speed_kmh=point.speed,
                ignition=point.ignition,
            )
            for point in points
        ],
        events=[
            TripEventRead(
                id=event.id,
                event_type=event.event_type,
                occurred_at=event.occurred_at,
                position_id=event.position_id,
                details=event.details or {},
            )
            for event in events
        ],
    )
