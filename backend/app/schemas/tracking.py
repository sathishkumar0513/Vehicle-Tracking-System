"""Tracking read schemas: current positions, position history and route."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

TRACKING_STATUSES = ("moving", "stopped", "offline", "unknown")


class CurrentPositionRead(BaseModel):
    vehicle_id: uuid.UUID
    registration_number: str
    category_code: str
    device_id: uuid.UUID
    fix_time: datetime
    latitude: float
    longitude: float
    speed_kmh: float | None
    course: float | None
    ignition: bool | None
    motion: bool | None
    status: str
    last_received_at: datetime


class PositionRead(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    vehicle_id: uuid.UUID | None
    fix_time: datetime
    received_at: datetime
    latitude: float
    longitude: float
    speed_kmh: float | None
    course: float | None
    altitude: float | None
    accuracy: float | None
    ignition: bool | None
    motion: bool | None
    battery_voltage: float | None
    external_power: bool | None
    source: str


class RoutePoint(BaseModel):
    fix_time: datetime
    latitude: float
    longitude: float
    speed_kmh: float | None
    course: float | None
    ignition: bool | None


class RouteRead(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    vehicle_id: uuid.UUID
    registration_number: str
    from_time: datetime = Field(alias="from")
    to_time: datetime = Field(alias="to")
    raw_point_count: int
    point_count: int
    points: list[RoutePoint]
