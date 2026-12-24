"""Company and company-settings schemas."""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field

CODE_PATTERN = r"^[a-z0-9][a-z0-9-]{1,49}$"


class CompanyAdminCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=200)
    password: str = Field(min_length=10, max_length=128)
    phone: str | None = Field(default=None, max_length=40)


class CompanyCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    code: str | None = Field(default=None, pattern=CODE_PATTERN)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=1000)
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    admin: CompanyAdminCreate | None = None


class CompanyUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=1000)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)


class CompanyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    code: str
    email: str | None
    phone: str | None
    address: str | None
    status: str
    timezone: str
    created_at: datetime
    updated_at: datetime


class CompanySettingsRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tenant_id: uuid.UUID
    timezone: str
    distance_unit: str
    speed_unit: str
    currency: str
    offline_threshold_minutes: int
    overspeed_threshold_kmh: Decimal | None
    stoppage_threshold_minutes: int
    updated_at: datetime


class CompanySettingsUpdate(BaseModel):
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    distance_unit: str | None = Field(default=None, pattern=r"^(km|mi)$")
    speed_unit: str | None = Field(default=None, pattern=r"^(kmh|mph)$")
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    offline_threshold_minutes: int | None = Field(default=None, ge=1, le=1440)
    overspeed_threshold_kmh: Decimal | None = Field(default=None, ge=1, le=300)
    stoppage_threshold_minutes: int | None = Field(default=None, ge=1, le=1440)
