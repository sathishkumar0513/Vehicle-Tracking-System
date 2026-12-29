"""Geofence schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, Field, model_validator


def _validate_polygon(polygon: list[list[float]] | None) -> None:
    if not polygon or len(polygon) < 3:
        raise ValueError("Polygon geofences require at least 3 points.")
    for point in polygon:
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError("Polygon points must be [latitude, longitude] pairs.")


class GeofenceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str | None = None
    shape_type: str = Field(default="circle", pattern=r"^(circle|polygon)$")
    center_latitude: float | None = None
    center_longitude: float | None = None
    radius_m: float | None = Field(default=None, gt=0)
    polygon: list[list[float]] | None = None
    vehicle_id: uuid.UUID | None = None
    is_active: bool = True

    @model_validator(mode="after")
    def validate_shape(self) -> "GeofenceCreate":
        if self.shape_type == "circle":
            if self.center_latitude is None or self.center_longitude is None or self.radius_m is None:
                raise ValueError("Circle geofences require center_latitude, center_longitude and radius_m.")
        else:
            _validate_polygon(self.polygon)
        return self


class GeofenceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    shape_type: str | None = Field(default=None, pattern=r"^(circle|polygon)$")
    center_latitude: float | None = None
    center_longitude: float | None = None
    radius_m: float | None = Field(default=None, gt=0)
    polygon: list[list[float]] | None = None
    vehicle_id: uuid.UUID | None = None
    is_active: bool | None = None

    @model_validator(mode="after")
    def validate_shape(self) -> "GeofenceUpdate":
        if self.shape_type == "circle":
            if self.center_latitude is None or self.center_longitude is None or self.radius_m is None:
                raise ValueError("Circle geofences require center_latitude, center_longitude and radius_m.")
        if self.polygon is not None:
            _validate_polygon(self.polygon)
        return self


class GeofenceRead(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    shape_type: str
    center_latitude: float | None
    center_longitude: float | None
    radius_m: float | None
    polygon: list[list[float]] | None
    vehicle_id: uuid.UUID | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
