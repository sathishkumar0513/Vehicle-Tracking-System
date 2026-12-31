"""Trip schemas: list items, detail, points, events and manual assignment."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, model_validator

TRIP_STATUSES = ("ongoing", "completed", "invalid")


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


class TripCreate(BaseModel):
    """Manual trip. A manual trip is a completed record with start and end time."""

    vehicle_id: uuid.UUID
    driver_id: uuid.UUID | None = None
    start_time: datetime
    end_time: datetime

    @model_validator(mode="after")
    def _validate_times(self) -> "TripCreate":
        if _utc(self.end_time) <= _utc(self.start_time):
            raise ValueError("end_time must be later than start_time.")
        return self


class TripAssignRequest(BaseModel):
    """Assign a driver and/or vehicle to an existing trip.

    Omitted fields stay unchanged. `driver_id: null` clears the driver.
    """

    vehicle_id: uuid.UUID | None = None
    driver_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _validate_fields(self) -> "TripAssignRequest":
        if "vehicle_id" in self.model_fields_set and self.vehicle_id is None:
            raise ValueError("vehicle_id must not be null.")
        return self


class TripRead(BaseModel):
    id: uuid.UUID
    vehicle_id: uuid.UUID
    registration_number: str
    device_id: uuid.UUID | None
    driver_id: uuid.UUID | None
    driver_name: str | None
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
