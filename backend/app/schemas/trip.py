"""Trip schemas: list items, detail, points and events."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel

TRIP_STATUSES = ("ongoing", "completed", "invalid")


class TripRead(BaseModel):
    id: uuid.UUID
    vehicle_id: uuid.UUID
    registration_number: str
    device_id: uuid.UUID
    status: str
    start_time: datetime
    end_time: datetime | None
    start_position_id: uuid.UUID | None
    end_position_id: uuid.UUID | None
    start_address: str | None
    end_address: str | None
    distance_km: float
    duration_seconds: int | None
    moving_seconds: int | None
    stoppage_seconds: int | None
    avg_speed_kmh: float | None
    max_speed_kmh: float | None
    created_at: datetime
    updated_at: datetime


class TripPointRead(BaseModel):
    id: uuid.UUID
    sequence: int
    position_id: uuid.UUID
    fix_time: datetime
    latitude: float
    longitude: float
    speed_kmh: float | None
    ignition: bool | None


class TripEventRead(BaseModel):
    id: uuid.UUID
    event_type: str
    occurred_at: datetime
    position_id: uuid.UUID | None
    details: dict[str, Any]


class TripDetailRead(TripRead):
    points: list[TripPointRead]
    events: list[TripEventRead]
