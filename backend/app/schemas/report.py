"""Report response schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field
from typing import Literal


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


class GeofenceEventRow(BaseModel):
    alert_id: uuid.UUID
    vehicle_id: uuid.UUID | None
    registration_number: str | None
    geofence_id: uuid.UUID | None
    geofence_name: str | None
    alert_type: str
    severity: str
    status: str
    occurred_at: datetime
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

REPORT_TYPES = (
    "daily",
    "trips",
    "distance",
    "idle",
    "overspeed",
    "geofence",
    "offline-vehicles",
    "device-health",
    "fleet-utilization",
)

ReportType = Literal[
    "daily",
    "trips",
    "distance",
    "idle",
    "overspeed",
    "geofence",
    "offline-vehicles",
    "device-health",
    "fleet-utilization",
]


class ReportExportCreate(BaseModel):
    report_type: ReportType
    format: str = Field(default="csv", pattern=r"^(csv|json)$")
    start_date: date | None = None
    end_date: date | None = None
    vehicle_id: uuid.UUID | None = None
    geofence_id: uuid.UUID | None = None


class ReportExportRead(BaseModel):
    id: uuid.UUID
    report_type: str
    format: str
    status: str
    parameters: dict
    created_at: datetime
    completed_at: datetime | None
    expires_at: datetime | None
    error: str | None = None
    download_url: str | None = None


class ReportScheduleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    report_type: ReportType
    format: str = Field(default="csv", pattern=r"^(csv|json)$")
    frequency: str = Field(default="daily", pattern=r"^(daily|weekly|monthly)$")
    parameters: dict = Field(default_factory=dict)
    timezone: str = Field(default="UTC", max_length=64)
    is_active: bool = True
    next_run_at: datetime


class ReportScheduleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    report_type: ReportType | None = Field(default=None)
    format: str | None = Field(default=None, pattern=r"^(csv|json)$")
    frequency: str | None = Field(default=None, pattern=r"^(daily|weekly|monthly)$")
    parameters: dict | None = None
    timezone: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None
    next_run_at: datetime | None = None


class ReportScheduleRead(BaseModel):
    id: uuid.UUID
    name: str
    report_type: str
    format: str
    frequency: str
    parameters: dict
    timezone: str
    is_active: bool
    next_run_at: datetime
    last_run_at: datetime | None
    created_at: datetime
    updated_at: datetime
