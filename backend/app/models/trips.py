"""Trip models: detected trips, trip points and trip events."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Double,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Trip(Base):
    __tablename__ = "trips"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id"], ["companies.id"], name="fk_trips_tenant_id_companies", ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_trips_vehicle_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "device_id"],
            ["gps_devices.tenant_id", "gps_devices.id"],
            name="fk_trips_device_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "driver_id"],
            ["drivers.tenant_id", "drivers.id"],
            name="fk_trips_driver_tenant",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_trips_tenant_scope_id"),
        Index("ix_trips_tenant_start", "tenant_id", "start_time"),
        Index("ix_trips_tenant_vehicle_start", "tenant_id", "vehicle_id", "start_time"),
        Index("ix_trips_tenant_driver", "tenant_id", "driver_id"),
        Index("ix_trips_tenant_status", "tenant_id", "status"),
        Index(
            "uq_trips_ongoing_vehicle",
            "vehicle_id",
            unique=True,
            postgresql_where=text("status = 'ongoing'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    device_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    driver_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'ongoing'"))
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    start_position_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    end_position_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    start_address: Mapped[str | None] = mapped_column(Text)
    end_address: Mapped[str | None] = mapped_column(Text)
    distance_km: Mapped[float] = mapped_column(Double, nullable=False, server_default=text("0"))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    moving_seconds: Mapped[int | None] = mapped_column(Integer)
    stoppage_seconds: Mapped[int | None] = mapped_column(Integer)
    avg_speed_kmh: Mapped[float | None] = mapped_column(Double)
    max_speed_kmh: Mapped[float | None] = mapped_column(Double)
    detection_meta: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class TripPoint(Base):
    __tablename__ = "trip_points"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_trip_points_tenant_id_companies",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "trip_id"],
            ["trips.tenant_id", "trips.id"],
            name="fk_trip_points_trip_tenant",
            ondelete="CASCADE",
        ),
        UniqueConstraint("trip_id", "sequence", name="uq_trip_points_trip_sequence"),
        UniqueConstraint("tenant_id", "position_id", name="uq_trip_points_tenant_position"),
        Index("ix_trip_points_tenant_trip", "tenant_id", "trip_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    trip_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    position_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    fix_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    latitude: Mapped[float] = mapped_column(Double, nullable=False)
    longitude: Mapped[float] = mapped_column(Double, nullable=False)
    speed: Mapped[float | None] = mapped_column(Double)
    ignition: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class TripEvent(Base):
    __tablename__ = "trip_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_trip_events_tenant_id_companies",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "trip_id"],
            ["trips.tenant_id", "trips.id"],
            name="fk_trip_events_trip_tenant",
            ondelete="CASCADE",
        ),
        Index(
            "ix_trip_events_tenant_trip_occurred",
            "tenant_id",
            "trip_id",
            "occurred_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    trip_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(String(30), nullable=False)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    position_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
