"""Fleet: vehicle categories, vehicles, GPS devices, assignments, device health + RLS.

Revision ID: 0002_fleet
Revises: 0001_identity_tenancy
Create Date: 2026-12-24
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_fleet"
down_revision = "0001_identity_tenancy"
branch_labels = None
depends_on = None

APP_ROLE = "sajo_vts_app"

CATEGORY_SEED: list[tuple[str, str]] = [
    ("bus", "Bus"),
    ("car", "Car"),
    ("van", "Van"),
    ("other", "Other"),
]


def seed_uuid(kind: str, code: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"https://sajo-vts.local/seed/{kind}/{code}")


def upgrade() -> None:
    # ---------- Global vehicle category catalog ----------
    op.create_table(
        "vehicle_categories",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(length=30), nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("default_speed_limit_kmh", sa.SmallInteger(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_vehicle_categories"),
        sa.UniqueConstraint("code", name="uq_vehicle_categories_code"),
    )

    categories_table = sa.table(
        "vehicle_categories",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
    )
    op.bulk_insert(
        categories_table,
        [
            {"id": seed_uuid("vehicle_category", code), "code": code, "name": name}
            for code, name in CATEGORY_SEED
        ],
    )

    # ---------- Vehicles ----------
    op.create_table(
        "vehicles",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("registration_number", sa.String(length=32), nullable=False),
        sa.Column("category_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("manufacturer", sa.String(length=100), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("fuel_type", sa.String(length=20), nullable=True),
        sa.Column("chassis_number", sa.String(length=64), nullable=True),
        sa.Column("engine_number", sa.String(length=64), nullable=True),
        sa.Column("registration_expiry", sa.Date(), nullable=True),
        sa.Column("insurance_expiry", sa.Date(), nullable=True),
        sa.Column("fitness_expiry", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column("odometer_km", sa.Numeric(precision=12, scale=2), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_vehicles"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_vehicles_tenant_id_id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_vehicles_tenant_id_companies", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["category_id"], ["vehicle_categories.id"], name="fk_vehicles_category_id_vehicle_categories"),
        sa.CheckConstraint("year IS NULL OR (year >= 1900 AND year <= 2100)", name="ck_vehicles_year_valid"),
        sa.CheckConstraint(
            "fuel_type IS NULL OR fuel_type IN ('petrol', 'diesel', 'cng', 'lpg', 'electric', 'hybrid', 'other')",
            name="ck_vehicles_fuel_type_valid",
        ),
        sa.CheckConstraint("status IN ('active', 'inactive', 'maintenance')", name="ck_vehicles_status_valid"),
        sa.CheckConstraint("odometer_km IS NULL OR odometer_km >= 0", name="ck_vehicles_odometer_non_negative"),
    )
    op.create_index(
        "uq_vehicles_tenant_registration_active",
        "vehicles",
        ["tenant_id", "registration_number"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index("ix_vehicles_tenant_id", "vehicles", ["tenant_id"])
    op.create_index("ix_vehicles_tenant_category", "vehicles", ["tenant_id", "category_id"])

    # ---------- GPS devices ----------
    op.create_table(
        "gps_devices",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("imei", sa.String(length=15), nullable=False),
        sa.Column("protocol", sa.String(length=30), nullable=False),
        sa.Column("manufacturer", sa.String(length=100), nullable=True),
        sa.Column("model", sa.String(length=100), nullable=True),
        sa.Column("firmware_version", sa.String(length=50), nullable=True),
        sa.Column("sim_number", sa.String(length=32), nullable=True),
        sa.Column("sim_operator", sa.String(length=60), nullable=True),
        sa.Column("apn", sa.String(length=100), nullable=True),
        sa.Column("traccar_device_id", sa.BigInteger(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column("last_communication_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_gps_devices"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_gps_devices_tenant_id_id"),
        sa.UniqueConstraint("traccar_device_id", name="uq_gps_devices_traccar_device_id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_gps_devices_tenant_id_companies", ondelete="CASCADE"),
        sa.CheckConstraint("imei ~ '^[0-9]{15}$'", name="ck_gps_devices_imei_format"),
        sa.CheckConstraint("status IN ('active', 'inactive', 'faulty')", name="ck_gps_devices_status_valid"),
    )
    # One active device per IMEI across the whole platform (archived rows free the IMEI).
    op.create_index(
        "uq_gps_devices_imei_active",
        "gps_devices",
        ["imei"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index("ix_gps_devices_tenant_id", "gps_devices", ["tenant_id"])

    # ---------- Device <-> vehicle assignments ----------
    op.create_table(
        "device_assignments",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("device_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("unassigned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("assigned_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("unassigned_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_device_assignments"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_device_assignments_tenant_id_companies", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["assigned_by"], ["users.id"], name="fk_device_assignments_assigned_by_users", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["unassigned_by"], ["users.id"], name="fk_device_assignments_unassigned_by_users", ondelete="SET NULL"),
        # Composite tenant FKs make cross-tenant device/vehicle links impossible.
        sa.ForeignKeyConstraint(
            ["tenant_id", "device_id"],
            ["gps_devices.tenant_id", "gps_devices.id"],
            name="fk_device_assignments_device_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_device_assignments_vehicle_tenant",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "unassigned_at IS NULL OR unassigned_at >= assigned_at",
            name="ck_device_assignments_unassign_after_assign",
        ),
    )
    op.create_index(
        "uq_device_assignments_active_device",
        "device_assignments",
        ["device_id"],
        unique=True,
        postgresql_where=sa.text("unassigned_at IS NULL"),
    )
    op.create_index(
        "uq_device_assignments_active_vehicle",
        "device_assignments",
        ["vehicle_id"],
        unique=True,
        postgresql_where=sa.text("unassigned_at IS NULL"),
    )
    op.create_index("ix_device_assignments_tenant_id", "device_assignments", ["tenant_id"])
    op.create_index("ix_device_assignments_vehicle_id", "device_assignments", ["vehicle_id"])

    # ---------- Device health snapshots (read-only in this increment) ----------
    op.create_table(
        "device_health",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("device_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("online", sa.Boolean(), nullable=True),
        sa.Column("last_communication_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("battery_voltage", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("external_power", sa.Boolean(), nullable=True),
        sa.Column("gps_fix", sa.Boolean(), nullable=True),
        sa.Column("satellites", sa.SmallInteger(), nullable=True),
        sa.Column("signal_strength", sa.SmallInteger(), nullable=True),
        sa.Column("raw", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_device_health"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_device_health_tenant_id_companies", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "device_id"],
            ["gps_devices.tenant_id", "gps_devices.id"],
            name="fk_device_health_device_tenant",
            ondelete="CASCADE",
        ),
    )
    op.create_index(
        "ix_device_health_device_recorded",
        "device_health",
        ["tenant_id", "device_id", sa.text("recorded_at DESC")],
    )

    # ---------- Row-Level Security: strict tenant scope ----------
    for table in ("vehicles", "gps_devices", "device_assignments", "device_health"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table} FOR ALL
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )

    # Category catalog is global and read-only for the runtime role.
    op.execute(f"REVOKE INSERT, UPDATE, DELETE ON vehicle_categories FROM {APP_ROLE}")


def downgrade() -> None:
    for table in ("device_health", "device_assignments", "gps_devices", "vehicles", "vehicle_categories"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
