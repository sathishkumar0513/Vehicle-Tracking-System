"""Report response schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel


class DailyMovementRow(BaseModel):
    report_date: date
    vehicle_id: uuid.UUID
    registration_number: str
    distance_km: float
    duration_seconds: int
    moving_seconds: int
    stoppage_seconds: int
    trips_count: int
    max_speed_kmh: float | None


class TripReportRow(BaseModel):
    trip_id: uuid.UUID
    vehicle_id: uuid.UUID
    registration_number: str
    status: str
    start_time: datetime
    end_time: datetime | None
    distance_km: float
    duration_seconds: int | None
    moving_seconds: int | None
    stoppage_seconds: int | None
    avg_speed_kmh: float | None
    max_speed_kmh: float | None


class DistanceRow(BaseModel):
    vehicle_id: uuid.UUID
    registration_number: str
    distance_km: float
    trips_count: int
    duration_seconds: int


class IdleRow(BaseModel):
    vehicle_id: uuid.UUID
    registration_number: str
    idle_seconds: int
    moving_seconds: int
    distance_km: float


class OverspeedRow(BaseModel):
    alert_id: uuid.UUID
    vehicle_id: uuid.UUID | None
    registration_number: str | None
    occurred_at: datetime
    speed_kmh: float | None
    threshold_kmh: float | None
    message: str


class OfflineVehicleRow(BaseModel):
    vehicle_id: uuid.UUID
    registration_number: str
    device_id: uuid.UUID | None
    last_communication_at: datetime | None
    minutes_offline: int | None


class DeviceHealthRow(BaseModel):
    device_id: uuid.UUID
    imei: str
    vehicle_id: uuid.UUID | None
    registration_number: str | None
    recorded_at: datetime
    online: bool | None
    gps_fix: bool | None
    satellites: int | None
    signal_strength: int | None
    battery_voltage: float | None


class FleetUtilizationRow(BaseModel):
    total_vehicles: int
    active_vehicles: int
    vehicles_with_trips: int
    total_distance_km: float
    total_trips: int
    total_duration_seconds: int