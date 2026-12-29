"""Alert schemas: rules, alerts and filters."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field, field_validator

ALERT_TYPES = (
    "overspeed",
    "offline",
    "ignition_on",
    "ignition_off",
    "geofence_entry",
    "geofence_exit",
    "power_disconnect",
    "device_online",
    "emergency",
    "unusual_stoppage",
)
ALERT_SEVERITIES = ("low", "medium", "high", "critical")
ALERT_STATUSES = ("open", "acknowledged", "resolved")

MAX_COOLDOWN_SECONDS = 604800


def _normalize_alert_type(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in ALERT_TYPES:
        raise ValueError(f"Alert type must be one of: {', '.join(ALERT_TYPES)}.")
    return normalized


def _normalize_severity(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in ALERT_SEVERITIES:
        raise ValueError(f"Severity must be one of: {', '.join(ALERT_SEVERITIES)}.")
    return normalized


def _normalize_name(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Rule name must not be blank.")
    return cleaned


def _normalize_description(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


class AlertRuleCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    alert_type: str = Field(max_length=30)
    severity: str = Field(default="medium", max_length=20)
    vehicle_id: uuid.UUID | None = None
    geofence_ids: list[uuid.UUID] | None = None
    threshold: dict[str, Any] = Field(default_factory=dict)
    cooldown_seconds: int = Field(default=0, ge=0, le=MAX_COOLDOWN_SECONDS)
    is_active: bool = True

    _norm_name = field_validator("name")(_normalize_name)
    _norm_description = field_validator("description")(_normalize_description)
    _norm_type = field_validator("alert_type")(_normalize_alert_type)
    _norm_severity = field_validator("severity")(_normalize_severity)


class AlertRuleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)
    alert_type: str | None = Field(default=None, max_length=30)
    severity: str | None = Field(default=None, max_length=20)
    vehicle_id: uuid.UUID | None = None
    geofence_ids: list[uuid.UUID] | None = None
    threshold: dict[str, Any] | None = None
    cooldown_seconds: int | None = Field(default=None, ge=0, le=MAX_COOLDOWN_SECONDS)
    is_active: bool | None = None

    @field_validator("name")
    @classmethod
    def _norm_name(cls, value: str | None) -> str | None:
        return _normalize_name(value) if value is not None else None

    @field_validator("description")
    @classmethod
    def _norm_description(cls, value: str | None) -> str | None:
        return _normalize_description(value)

    @field_validator("alert_type")
    @classmethod
    def _norm_type(cls, value: str | None) -> str | None:
        return _normalize_alert_type(value) if value is not None else None

    @field_validator("severity")
    @classmethod
    def _norm_severity(cls, value: str | None) -> str | None:
        return _normalize_severity(value) if value is not None else None


class AlertRuleRead(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    alert_type: str
    severity: str
    vehicle_id: uuid.UUID | None
    vehicle_registration_number: str | None
    geofence_ids: list[uuid.UUID]
    geofence_names: list[str]
    inactive_geofence_ids: list[uuid.UUID]
    deleted_geofence_ids: list[uuid.UUID]
    threshold: dict[str, Any]
    cooldown_seconds: int
    is_active: bool
    created_by: uuid.UUID | None
    updated_by: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class AlertRead(BaseModel):
    id: uuid.UUID
    vehicle_id: uuid.UUID | None
    registration_number: str | None
    device_id: uuid.UUID | None
    trip_id: uuid.UUID | None
    rule_id: uuid.UUID | None
    alert_type: str
    severity: str
    status: str
    occurred_at: datetime
    position_id: uuid.UUID | None
    message: str
    details: dict[str, Any]
    acknowledged_by: uuid.UUID | None
    acknowledged_at: datetime | None
    resolved_by: uuid.UUID | None
    resolved_at: datetime | None
    created_at: datetime
    updated_at: datetime


class NotificationDeliveryLogRead(BaseModel):
    id: uuid.UUID
    channel: str
    provider: str
    attempt: int
    status: str
    provider_message_id: str | None
    error: str | None
    attempted_at: datetime
    created_at: datetime


class NotificationRead(BaseModel):
    id: uuid.UUID
    alert_id: uuid.UUID
    channel: str
    status: str
    attempts: int
    last_error: str | None
    sent_at: datetime | None
    created_at: datetime
    updated_at: datetime
    delivery_logs: list[NotificationDeliveryLogRead]
