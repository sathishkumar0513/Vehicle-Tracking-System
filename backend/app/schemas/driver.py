"""Driver schemas."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


DRIVER_STATUSES = ("active", "inactive")


class DriverCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    license_number: str | None = Field(default=None, max_length=64)
    license_expiry: date | None = None
    status: str = Field(default="active")
    notes: str | None = Field(default=None, max_length=2000)


class DriverUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    license_number: str | None = Field(default=None, max_length=64)
    license_expiry: date | None = None
    status: str | None = None
    notes: str | None = Field(default=None, max_length=2000)


class DriverRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    full_name: str
    phone: str | None
    license_number: str | None
    license_expiry: date | None
    status: str
    notes: str | None
    created_at: datetime
    updated_at: datetime