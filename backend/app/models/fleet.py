"""Fleet models: vehicle categories, vehicles, GPS devices, assignments, health."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class VehicleCategory(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "vehicle_categories"

    code: Mapped[str] = mapped_column(String(30), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    default_speed_limit_kmh: Mapped[int | None] = mapped_column(SmallInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Vehicle(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "vehicles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_vehicles_tenant_id_id"),
        Index(
            "uq_vehicles_tenant_registration_active",
            "tenant_id",
            "registration_number",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_vehicles_tenant_id", "tenant_id"),
        Index("ix_vehicles_tenant_category", "tenant_id", "category_id"),
        CheckConstraint("year IS NULL OR (year >= 1900 AND year <= 2100)", name="year_valid"),
        CheckConstraint(
            "fuel_type IS NULL OR fuel_type IN ('petrol', 'diesel', 'cng', 'lpg', 'electric', 'hybrid', 'other')",
            name="fuel_type_valid",
        ),
        CheckConstraint("status IN ('active', 'inactive', 'maintenance')", name="status_valid"),
        CheckConstraint("odometer_km IS NULL OR odometer_km >= 0", name="odometer_non_negative"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    registration_number: Mapped[str] = mapped_column(String(32), nullable=False)
    category_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("vehicle_categories.id"), nullable=False
    )
    manufacturer: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    year: Mapped[int | None] = mapped_column(Integer)
    fuel_type: Mapped[str | None] = mapped_column(String(20))
    chassis_number: Mapped[str | None] = mapped_column(String(64))
    engine_number: Mapped[str | None] = mapped_column(String(64))
    registration_expiry: Mapped[date | None] = mapped_column(Date)
    insurance_expiry: Mapped[date | None] = mapped_column(Date)
    fitness_expiry: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    odometer_km: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GpsDevice(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "gps_devices"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_gps_devices_tenant_id_id"),
        UniqueConstraint("traccar_device_id", name="uq_gps_devices_traccar_device_id"),
        Index(
            "uq_gps_devices_imei_active",
            "imei",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_gps_devices_tenant_id", "tenant_id"),
        CheckConstraint("imei ~ '^[0-9]{15}$'", name="imei_format"),
        CheckConstraint("status IN ('active', 'inactive', 'faulty')", name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    imei: Mapped[str] = mapped_column(String(15), nullable=False)
    protocol: Mapped[str] = mapped_column(String(30), nullable=False)
    manufacturer: Mapped[str | None] = mapped_column(String(100))
    model: Mapped[str | None] = mapped_column(String(100))
    firmware_version: Mapped[str | None] = mapped_column(String(50))
    sim_number: Mapped[str | None] = mapped_column(String(32))
    sim_operator: Mapped[str | None] = mapped_column(String(60))
    apn: Mapped[str | None] = mapped_column(String(100))
    traccar_device_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    last_communication_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceAssignment(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "device_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "device_id"],
            ["gps_devices.tenant_id", "gps_devices.id"],
            name="fk_device_assignments_device_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_device_assignments_vehicle_tenant",
            ondelete="CASCADE",
        ),
        Index(
            "uq_device_assignments_active_device",
            "device_id",
            unique=True,
            postgresql_where=text("unassigned_at IS NULL"),
        ),
        Index(
            "uq_device_assignments_active_vehicle",
            "vehicle_id",
            unique=True,
            postgresql_where=text("unassigned_at IS NULL"),
        ),
        Index("ix_device_assignments_tenant_id", "tenant_id"),
        Index("ix_device_assignments_vehicle_id", "vehicle_id"),
        CheckConstraint("unassigned_at IS NULL OR unassigned_at >= assigned_at", name="unassign_after_assign"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    unassigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    unassigned_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    note: Mapped[str | None] = mapped_column(String(255))


class DeviceHealth(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "device_health"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "device_id"],
            ["gps_devices.tenant_id", "gps_devices.id"],
            name="fk_device_health_device_tenant",
            ondelete="CASCADE",
        ),
        Index("ix_device_health_device_recorded", "tenant_id", "device_id", "recorded_at"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    device_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    online: Mapped[bool | None] = mapped_column(Boolean)
    last_communication_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    battery_voltage: Mapped[Decimal | None] = mapped_column(Numeric(6, 2))
    external_power: Mapped[bool | None] = mapped_column(Boolean)
    gps_fix: Mapped[bool | None] = mapped_column(Boolean)
    satellites: Mapped[int | None] = mapped_column(SmallInteger)
    signal_strength: Mapped[int | None] = mapped_column(SmallInteger)
    raw: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Driver(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "drivers"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_drivers_tenant_id_id"),
        Index(
            "uq_drivers_tenant_license_active",
            "tenant_id",
            "license_number",
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND license_number IS NOT NULL"),
        ),
        Index("ix_drivers_tenant_id", "tenant_id"),
        Index("ix_drivers_tenant_vehicle", "tenant_id", "vehicle_id"),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_drivers_vehicle_tenant",
        ),
        CheckConstraint("status IN ('active', 'inactive')", name="ck_drivers_status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("companies.id", ondelete="CASCADE"), nullable=False
    )
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(40))
    license_number: Mapped[str | None] = mapped_column(String(64))
    license_expiry: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    notes: Mapped[str | None] = mapped_column(Text)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
