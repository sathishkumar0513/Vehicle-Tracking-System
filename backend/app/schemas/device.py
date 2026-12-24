"""GPS device, assignment and health schemas."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_PROTOCOLS = ("gt06", "ais140", "other")
DEVICE_STATUSES = ("active", "inactive", "faulty")


def normalize_imei(value: str) -> str:
    cleaned = re.sub(r"[\s-]+", "", value)
    if not re.fullmatch(r"[0-9]{15}", cleaned):
        raise ValueError("IMEI must be exactly 15 digits.")
    return cleaned


def _validate_protocol(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in ALLOWED_PROTOCOLS:
        raise ValueError(f"Protocol must be one of: {', '.join(ALLOWED_PROTOCOLS)}.")
    return normalized


def _validate_status(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in DEVICE_STATUSES:
        raise ValueError(f"Status must be one of: {', '.join(DEVICE_STATUSES)}.")
    return normalized


class DeviceCreate(BaseModel):
    imei: str = Field(min_length=1, max_length=32)
    protocol: str = Field(min_length=2, max_length=30)
    manufacturer: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    firmware_version: str | None = Field(default=None, max_length=50)
    sim_number: str | None = Field(default=None, max_length=32)
    sim_operator: str | None = Field(default=None, max_length=60)
    apn: str | None = Field(default=None, max_length=100)
    status: str = Field(default="active")

    _norm_imei = field_validator("imei")(normalize_imei)
    _norm_protocol = field_validator("protocol")(_validate_protocol)
    _norm_status = field_validator("status")(_validate_status)


class DeviceUpdate(BaseModel):
    protocol: str | None = Field(default=None, min_length=2, max_length=30)
    manufacturer: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    firmware_version: str | None = Field(default=None, max_length=50)
    sim_number: str | None = Field(default=None, max_length=32)
    sim_operator: str | None = Field(default=None, max_length=60)
    apn: str | None = Field(default=None, max_length=100)
    status: str | None = None

    @field_validator("protocol")
    @classmethod
    def _norm_protocol(cls, value: str | None) -> str | None:
        return _validate_protocol(value) if value is not None else None

    @field_validator("status")
    @classmethod
    def _norm_status(cls, value: str | None) -> str | None:
        return _validate_status(value) if value is not None else None


class AssignedVehicleSummary(BaseModel):
    vehicle_id: uuid.UUID
    registration_number: str
    category_code: str


class DeviceRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    imei: str
    protocol: str
    manufacturer: str | None
    model: str | None
    firmware_version: str | None
    sim_number: str | None
    sim_operator: str | None
    apn: str | None
    status: str
    last_communication_at: datetime | None
    traccar_registered: bool
    assigned_vehicle: AssignedVehicleSummary | None
    assigned_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DeviceAssignRequest(BaseModel):
    vehicle_id: uuid.UUID


class DeviceAssignmentRead(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    vehicle_id: uuid.UUID
    vehicle_registration_number: str
    assigned_at: datetime
    unassigned_at: datetime | None
    assigned_by: uuid.UUID | None
    unassigned_by: uuid.UUID | None
    is_active: bool
    note: str | None


class DeviceHealthRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    recorded_at: datetime
    online: bool | None
    last_communication_at: datetime | None
    battery_voltage: Decimal | None
    external_power: bool | None
    gps_fix: bool | None
    satellites: int | None
    signal_strength: int | None


class DeviceHealthResponse(BaseModel):
    latest: DeviceHealthRead | None
    recent: list[DeviceHealthRead]
