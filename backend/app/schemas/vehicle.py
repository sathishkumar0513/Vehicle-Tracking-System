"""Vehicle and vehicle-category schemas."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

FUEL_TYPES = ("petrol", "diesel", "cng", "lpg", "electric", "hybrid", "other")
VEHICLE_STATUSES = ("active", "inactive", "maintenance")
_REGISTRATION_RE = re.compile(r"^[A-Z0-9]{4,20}$")


def normalize_registration(value: str) -> str:
    """Canonical form: uppercase with spaces and hyphens removed (KA01AB1234)."""
    compact = re.sub(r"[\s-]+", "", value.upper())
    if not _REGISTRATION_RE.fullmatch(compact):
        raise ValueError("Registration number must have 4 to 20 letters or digits.")
    return compact


def _validate_category(value: str) -> str:
    code = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,29}", code):
        raise ValueError("Category must be a valid category code.")
    return code


def _validate_fuel_type(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized not in FUEL_TYPES:
        raise ValueError(f"Fuel type must be one of: {', '.join(FUEL_TYPES)}.")
    return normalized


class VehicleCreate(BaseModel):
    registration_number: str = Field(min_length=1, max_length=64)
    category: str = Field(default="other", min_length=2, max_length=30)
    manufacturer: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    year: int | None = Field(default=None, ge=1900, le=2100)
    fuel_type: str | None = Field(default=None, max_length=20)
    chassis_number: str | None = Field(default=None, max_length=64)
    engine_number: str | None = Field(default=None, max_length=64)
    registration_expiry: date | None = None
    insurance_expiry: date | None = None
    fitness_expiry: date | None = None
    status: str = Field(default="active")
    odometer_km: Decimal | None = Field(default=None, ge=0, le=10_000_000)

    _norm_registration = field_validator("registration_number")(normalize_registration)
    _norm_category = field_validator("category")(_validate_category)
    _norm_fuel = field_validator("fuel_type")(_validate_fuel_type)

    @field_validator("status")
    @classmethod
    def _validate_status(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in VEHICLE_STATUSES:
            raise ValueError(f"Status must be one of: {', '.join(VEHICLE_STATUSES)}.")
        return normalized


class VehicleUpdate(BaseModel):
    registration_number: str | None = Field(default=None, min_length=1, max_length=64)
    category: str | None = Field(default=None, min_length=2, max_length=30)
    manufacturer: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=100)
    year: int | None = Field(default=None, ge=1900, le=2100)
    fuel_type: str | None = Field(default=None, max_length=20)
    chassis_number: str | None = Field(default=None, max_length=64)
    engine_number: str | None = Field(default=None, max_length=64)
    registration_expiry: date | None = None
    insurance_expiry: date | None = None
    fitness_expiry: date | None = None
    status: str | None = None
    odometer_km: Decimal | None = Field(default=None, ge=0, le=10_000_000)

    @field_validator("registration_number")
    @classmethod
    def _norm_registration(cls, value: str | None) -> str | None:
        return normalize_registration(value) if value is not None else None

    @field_validator("category")
    @classmethod
    def _norm_category(cls, value: str | None) -> str | None:
        return _validate_category(value) if value is not None else None

    @field_validator("fuel_type")
    @classmethod
    def _norm_fuel(cls, value: str | None) -> str | None:
        return _validate_fuel_type(value)

    @field_validator("status")
    @classmethod
    def _validate_status(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = value.strip().lower()
        if normalized not in VEHICLE_STATUSES:
            raise ValueError(f"Status must be one of: {', '.join(VEHICLE_STATUSES)}.")
        return normalized


class AssignedDeviceSummary(BaseModel):
    device_id: uuid.UUID
    imei: str
    protocol: str
    status: str


class VehicleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    registration_number: str
    category_code: str
    category_name: str
    manufacturer: str | None
    model: str | None
    year: int | None
    fuel_type: str | None
    chassis_number: str | None
    engine_number: str | None
    registration_expiry: date | None
    insurance_expiry: date | None
    fitness_expiry: date | None
    status: str
    odometer_km: Decimal | None
    assigned_device: AssignedDeviceSummary | None
    created_at: datetime
    updated_at: datetime


class VehicleCategoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str
    description: str | None
    default_speed_limit_kmh: int | None
