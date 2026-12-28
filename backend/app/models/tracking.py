"""Tracking models: partitioned positions and latest current positions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Double,
    ForeignKeyConstraint,
    Index,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Position(Base):
    __tablename__ = "positions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id"], ["companies.id"], name="fk_positions_tenant_id_companies", ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "device_id"],
            ["gps_devices.tenant_id", "gps_devices.id"],
            name="fk_positions_device_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_positions_vehicle_tenant",
        ),
        Index(
            "uq_positions_dedupe",
            "tenant_id",
            "device_id",
            "traccar_position_id",
            "fix_time",
            unique=True,
        ),
        {"postgresql_partition_by": "RANGE (fix_time)"},
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    traccar_position_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'traccar'"))
    fix_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    latitude: Mapped[float] = mapped_column(Double, nullable=False)
    longitude: Mapped[float] = mapped_column(Double, nullable=False)
    speed: Mapped[float | None] = mapped_column(Double)
    course: Mapped[float | None] = mapped_column(Double)
    altitude: Mapped[float | None] = mapped_column(Double)
    accuracy: Mapped[float | None] = mapped_column(Double)
    ignition: Mapped[bool | None] = mapped_column(Boolean)
    motion: Mapped[bool | None] = mapped_column(Boolean)
    battery_voltage: Mapped[float | None] = mapped_column(Double)
    external_power: Mapped[bool | None] = mapped_column(Boolean)
    attributes: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class CurrentPosition(Base):
    __tablename__ = "current_positions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_current_positions_tenant_id_companies",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "device_id"],
            ["gps_devices.tenant_id", "gps_devices.id"],
            name="fk_current_positions_device_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_current_positions_vehicle_tenant",
        ),
        Index("ix_current_positions_tenant_vehicle", "tenant_id", "vehicle_id"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    traccar_position_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    fix_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    latitude: Mapped[float] = mapped_column(Double, nullable=False)
    longitude: Mapped[float] = mapped_column(Double, nullable=False)
    speed: Mapped[float | None] = mapped_column(Double)
    course: Mapped[float | None] = mapped_column(Double)
    ignition: Mapped[bool | None] = mapped_column(Boolean)
    motion: Mapped[bool | None] = mapped_column(Boolean)
    external_power: Mapped[bool | None] = mapped_column(Boolean)
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'unknown'")
    )
    stopped_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
