"""Report aggregation services."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import api_error
from app.models.alerts import Alert
from app.models.fleet import DeviceAssignment, DeviceHealth, GpsDevice, Vehicle
from app.models.trips import Trip
from app.schemas.report import (
    DailyMovementRow,
    DeviceHealthRow,
    DistanceRow,
    FleetUtilizationRow,
    GeofenceEventRow,
    IdleRow,
    OfflineVehicleRow,
    OverspeedRow,
    TripReportRow,
)


def _start_dt(value: date) -> datetime:
    return datetime.combine(value, time.min, tzinfo=timezone.utc)


def _end_dt(value: date) -> datetime:
    return datetime.combine(value, time.max, tzinfo=timezone.utc)


def _validate_range(start_date: date, end_date: date) -> None:
    if end_date < start_date:
        raise api_error(400, "invalid_range", "end_date must be on or after start_date.")


async def daily_movement(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    start_date: date,
    end_date: date,
    vehicle_id: uuid.UUID | None,
    limit: int | None = None,
) -> list[DailyMovementRow]:
    _validate_range(start_date, end_date)
    conditions = [
        Trip.tenant_id == tenant_id,
        Trip.start_time >= _start_dt(start_date),
        Trip.start_time <= _end_dt(end_date),
    ]
    if vehicle_id is not None:
        conditions.append(Trip.vehicle_id == vehicle_id)
    stmt = (
        select(
            func.date(Trip.start_time).label("report_date"),
            Trip.vehicle_id,
            Vehicle.registration_number,
            func.coalesce(func.sum(Trip.distance_km), 0).label("distance_km"),
            func.coalesce(func.sum(Trip.duration_seconds), 0).label("duration_seconds"),
            func.coalesce(func.sum(Trip.moving_seconds), 0).label("moving_seconds"),
            func.coalesce(func.sum(Trip.stoppage_seconds), 0).label("stoppage_seconds"),
            func.count(Trip.id).label("trips_count"),
            func.max(Trip.max_speed_kmh).label("max_speed_kmh"),
        )
        .join(Vehicle, and_(Vehicle.tenant_id == Trip.tenant_id, Vehicle.id == Trip.vehicle_id))
        .where(*conditions)
        .group_by(func.date(Trip.start_time), Trip.vehicle_id, Vehicle.registration_number)
        .order_by(func.date(Trip.start_time).desc(), Vehicle.registration_number)
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = (await session.execute(stmt)).all()
    return [
        DailyMovementRow(
            report_date=row.report_date,
            vehicle_id=row.vehicle_id,
            registration_number=row.registration_number,
            distance_km=float(row.distance_km or 0),
            duration_seconds=int(row.duration_seconds or 0),
            moving_seconds=int(row.moving_seconds or 0),
            stoppage_seconds=int(row.stoppage_seconds or 0),
            trips_count=int(row.trips_count or 0),
            max_speed_kmh=float(row.max_speed_kmh) if row.max_speed_kmh is not None else None,
        )
        for row in rows
    ]


async def trips_report(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    start_date: date,
    end_date: date,
    vehicle_id: uuid.UUID | None,
    status: str | None,
    limit: int | None = None,
) -> list[TripReportRow]:
    _validate_range(start_date, end_date)
    conditions = [
        Trip.tenant_id == tenant_id,
        Trip.start_time >= _start_dt(start_date),
        Trip.start_time <= _end_dt(end_date),
    ]
    if vehicle_id is not None:
        conditions.append(Trip.vehicle_id == vehicle_id)
    if status is not None:
        conditions.append(Trip.status == status)
    stmt = (
        select(Trip, Vehicle.registration_number)
        .join(Vehicle, and_(Vehicle.tenant_id == Trip.tenant_id, Vehicle.id == Trip.vehicle_id))
        .where(*conditions)
        .order_by(Trip.start_time.desc())
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = (await session.execute(stmt)).all()
    result: list[TripReportRow] = []
    for trip, registration_number in rows:
        result.append(
            TripReportRow(
                trip_id=trip.id,
                vehicle_id=trip.vehicle_id,
                registration_number=registration_number,
                status=trip.status,
                start_time=trip.start_time,
                end_time=trip.end_time,
                distance_km=float(trip.distance_km or 0),
                duration_seconds=trip.duration_seconds,
                moving_seconds=trip.moving_seconds,
                stoppage_seconds=trip.stoppage_seconds,
                avg_speed_kmh=trip.avg_speed_kmh,
                max_speed_kmh=trip.max_speed_kmh,
            )
        )
    return result


async def distance_report(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    start_date: date,
    end_date: date,
    vehicle_id: uuid.UUID | None,
    limit: int | None = None,
) -> list[DistanceRow]:
    _validate_range(start_date, end_date)
    conditions = [
        Trip.tenant_id == tenant_id,
        Trip.start_time >= _start_dt(start_date),
        Trip.start_time <= _end_dt(end_date),
    ]
    if vehicle_id is not None:
        conditions.append(Trip.vehicle_id == vehicle_id)
    stmt = (
        select(
            Trip.vehicle_id,
            Vehicle.registration_number,
            func.coalesce(func.sum(Trip.distance_km), 0).label("distance_km"),
            func.count(Trip.id).label("trips_count"),
            func.coalesce(func.sum(Trip.duration_seconds), 0).label("duration_seconds"),
        )
        .join(Vehicle, and_(Vehicle.tenant_id == Trip.tenant_id, Vehicle.id == Trip.vehicle_id))
        .where(*conditions)
        .group_by(Trip.vehicle_id, Vehicle.registration_number)
        .order_by(Vehicle.registration_number)
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = (await session.execute(stmt)).all()
    return [
        DistanceRow(
            vehicle_id=row.vehicle_id,
            registration_number=row.registration_number,
            distance_km=float(row.distance_km or 0),
            trips_count=int(row.trips_count or 0),
            duration_seconds=int(row.duration_seconds or 0),
        )
        for row in rows
    ]


async def idle_report(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    start_date: date,
    end_date: date,
    vehicle_id: uuid.UUID | None,
    limit: int | None = None,
) -> list[IdleRow]:
    _validate_range(start_date, end_date)
    conditions = [
        Trip.tenant_id == tenant_id,
        Trip.start_time >= _start_dt(start_date),
        Trip.start_time <= _end_dt(end_date),
    ]
    if vehicle_id is not None:
        conditions.append(Trip.vehicle_id == vehicle_id)
    stmt = (
        select(
            Trip.vehicle_id,
            Vehicle.registration_number,
            func.coalesce(func.sum(Trip.stoppage_seconds), 0).label("idle_seconds"),
            func.coalesce(func.sum(Trip.moving_seconds), 0).label("moving_seconds"),
            func.coalesce(func.sum(Trip.distance_km), 0).label("distance_km"),
        )
        .join(Vehicle, and_(Vehicle.tenant_id == Trip.tenant_id, Vehicle.id == Trip.vehicle_id))
        .where(*conditions)
        .group_by(Trip.vehicle_id, Vehicle.registration_number)
        .order_by(Vehicle.registration_number)
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = (await session.execute(stmt)).all()
    return [
        IdleRow(
            vehicle_id=row.vehicle_id,
            registration_number=row.registration_number,
            idle_seconds=int(row.idle_seconds or 0),
            moving_seconds=int(row.moving_seconds or 0),
            distance_km=float(row.distance_km or 0),
        )
        for row in rows
    ]


async def overspeed_report(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    start_date: date,
    end_date: date,
    vehicle_id: uuid.UUID | None,
    limit: int | None = None,
) -> list[OverspeedRow]:
    _validate_range(start_date, end_date)
    conditions = [
        Alert.tenant_id == tenant_id,
        Alert.alert_type == "overspeed",
        Alert.occurred_at >= _start_dt(start_date),
        Alert.occurred_at <= _end_dt(end_date),
    ]
    if vehicle_id is not None:
        conditions.append(Alert.vehicle_id == vehicle_id)
    stmt = (
        select(Alert, Vehicle.registration_number)
        .outerjoin(Vehicle, and_(Vehicle.tenant_id == Alert.tenant_id, Vehicle.id == Alert.vehicle_id))
        .where(*conditions)
        .order_by(Alert.occurred_at.desc())
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = (await session.execute(stmt)).all()
    result: list[OverspeedRow] = []
    for alert, registration_number in rows:
        details = alert.details or {}
        result.append(
            OverspeedRow(
                alert_id=alert.id,
                vehicle_id=alert.vehicle_id,
                registration_number=registration_number,
                occurred_at=alert.occurred_at,
                speed_kmh=details.get("speed_kmh"),
                threshold_kmh=details.get("threshold_kmh"),
                message=alert.message,
            )
        )
    return result


async def geofence_report(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    start_date: date,
    end_date: date,
    vehicle_id: uuid.UUID | None,
    geofence_id: uuid.UUID | None = None,
    limit: int | None = None,
) -> list[GeofenceEventRow]:
    _validate_range(start_date, end_date)
    conditions = [
        Alert.tenant_id == tenant_id,
        Alert.alert_type.in_(("geofence_entry", "geofence_exit")),
        Alert.occurred_at >= _start_dt(start_date),
        Alert.occurred_at <= _end_dt(end_date),
    ]
    if vehicle_id is not None:
        conditions.append(Alert.vehicle_id == vehicle_id)
    if geofence_id is not None:
        conditions.append(Alert.details["geofence_id"].astext == str(geofence_id))
    stmt = (
        select(Alert, Vehicle.registration_number)
        .outerjoin(Vehicle, and_(Vehicle.tenant_id == Alert.tenant_id, Vehicle.id == Alert.vehicle_id))
        .where(*conditions)
        .order_by(Alert.occurred_at.desc(), Alert.id.desc())
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = (await session.execute(stmt)).all()
    result: list[GeofenceEventRow] = []
    for alert, registration_number in rows:
        details = alert.details or {}
        raw_geofence_id = details.get("geofence_id")
        parsed_geofence_id: uuid.UUID | None = None
        if raw_geofence_id is not None:
            try:
                parsed_geofence_id = uuid.UUID(str(raw_geofence_id))
            except ValueError:
                parsed_geofence_id = None
        result.append(
            GeofenceEventRow(
                alert_id=alert.id,
                vehicle_id=alert.vehicle_id,
                registration_number=registration_number,
                geofence_id=parsed_geofence_id,
                geofence_name=details.get("geofence_name"),
                alert_type=alert.alert_type,
                severity=alert.severity,
                status=alert.status,
                occurred_at=alert.occurred_at,
                message=alert.message,
            )
        )
    return result


async def offline_vehicles_report(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    minutes: int,
    limit: int | None = None,
) -> list[OfflineVehicleRow]:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(minutes=minutes)
    stmt = (
        select(Vehicle, GpsDevice)
        .join(
            DeviceAssignment,
            and_(
                DeviceAssignment.tenant_id == Vehicle.tenant_id,
                DeviceAssignment.vehicle_id == Vehicle.id,
                DeviceAssignment.unassigned_at.is_(None),
            ),
        )
        .join(
            GpsDevice,
            and_(GpsDevice.tenant_id == DeviceAssignment.tenant_id, GpsDevice.id == DeviceAssignment.device_id),
        )
        .where(Vehicle.tenant_id == tenant_id, Vehicle.deleted_at.is_(None))
        .order_by(Vehicle.registration_number)
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = (await session.execute(stmt)).all()
    result: list[OfflineVehicleRow] = []
    for vehicle, device in rows:
        last_comm = device.last_communication_at
        offline = last_comm is None or last_comm < cutoff
        if not offline:
            continue
        minutes_offline = None
        if last_comm is not None:
            minutes_offline = int((now - last_comm).total_seconds() // 60)
        result.append(
            OfflineVehicleRow(
                vehicle_id=vehicle.id,
                registration_number=vehicle.registration_number,
                device_id=device.id,
                last_communication_at=last_comm,
                minutes_offline=minutes_offline,
            )
        )
    return result


async def device_health_report(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    device_id: uuid.UUID | None,
    limit: int | None = None,
) -> list[DeviceHealthRow]:
    # latest health row per device
    subq = (
        select(
            DeviceHealth.device_id,
            func.max(DeviceHealth.recorded_at).label("max_recorded"),
        )
        .where(DeviceHealth.tenant_id == tenant_id)
        .group_by(DeviceHealth.device_id)
        .subquery()
    )
    conditions = [DeviceHealth.tenant_id == tenant_id]
    if device_id is not None:
        conditions.append(DeviceHealth.device_id == device_id)
    stmt = (
        select(DeviceHealth, GpsDevice)
        .join(subq, and_(subq.c.device_id == DeviceHealth.device_id, subq.c.max_recorded == DeviceHealth.recorded_at))
        .join(GpsDevice, and_(GpsDevice.tenant_id == DeviceHealth.tenant_id, GpsDevice.id == DeviceHealth.device_id))
        .where(*conditions)
        .order_by(GpsDevice.imei)
    )
    if limit is not None:
        stmt = stmt.limit(limit)
    rows = (await session.execute(stmt)).all()
    result: list[DeviceHealthRow] = []
    for health, device in rows:
        # find active vehicle assignment if any
        assignment = await session.scalar(
            select(DeviceAssignment).where(
                DeviceAssignment.tenant_id == tenant_id,
                DeviceAssignment.device_id == device.id,
                DeviceAssignment.unassigned_at.is_(None),
            )
        )
        vehicle = None
        if assignment is not None:
            vehicle = await session.scalar(
                select(Vehicle).where(
                    Vehicle.tenant_id == tenant_id,
                    Vehicle.id == assignment.vehicle_id,
                    Vehicle.deleted_at.is_(None),
                )
            )
        result.append(
            DeviceHealthRow(
                device_id=device.id,
                imei=device.imei,
                vehicle_id=vehicle.id if vehicle is not None else None,
                registration_number=vehicle.registration_number if vehicle is not None else None,
                recorded_at=health.recorded_at,
                online=health.online,
                gps_fix=health.gps_fix,
                satellites=health.satellites,
                signal_strength=health.signal_strength,
                battery_voltage=float(health.battery_voltage) if health.battery_voltage is not None else None,
            )
        )
    return result


async def fleet_utilization(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    start_date: date,
    end_date: date,
) -> FleetUtilizationRow:
    _validate_range(start_date, end_date)
    total_vehicles = await session.scalar(
        select(func.count()).select_from(Vehicle).where(
            Vehicle.tenant_id == tenant_id, Vehicle.deleted_at.is_(None)
        )
    )
    active_vehicles = await session.scalar(
        select(func.count()).select_from(Vehicle).where(
            Vehicle.tenant_id == tenant_id, Vehicle.deleted_at.is_(None), Vehicle.status == "active"
        )
    )
    agg = await session.execute(
        select(
            func.count(func.distinct(Trip.vehicle_id)).label("vehicles_with_trips"),
            func.coalesce(func.sum(Trip.distance_km), 0).label("total_distance_km"),
            func.count(Trip.id).label("total_trips"),
            func.coalesce(func.sum(Trip.duration_seconds), 0).label("total_duration_seconds"),
        ).where(
            Trip.tenant_id == tenant_id,
            Trip.start_time >= _start_dt(start_date),
            Trip.start_time <= _end_dt(end_date),
        )
    )
    row = agg.one()
    return FleetUtilizationRow(
        total_vehicles=int(total_vehicles or 0),
        active_vehicles=int(active_vehicles or 0),
        vehicles_with_trips=int(row.vehicles_with_trips or 0),
        total_distance_km=float(row.total_distance_km or 0),
        total_trips=int(row.total_trips or 0),
        total_duration_seconds=int(row.total_duration_seconds or 0),
    )