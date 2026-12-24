"""Tracking: partitioned positions, current positions, device mapping functions + RLS.

Revision ID: 0003_tracking
Revises: 0002_fleet
Create Date: 2026-12-24
"""

from __future__ import annotations

from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_tracking"
down_revision = "0002_fleet"
branch_labels = None
depends_on = None

APP_ROLE = "sajo_vts_app"

RESOLVER_SIGNATURES = (
    ("app_resolve_device_by_traccar_id", "bigint"),
    ("app_resolve_device_by_imei", "text"),
)


def _month_start(year: int, month: int) -> datetime:
    return datetime(year, month, 1, tzinfo=timezone.utc)


def _add_months(moment: datetime, months: int) -> datetime:
    total = moment.year * 12 + (moment.month - 1) + months
    return _month_start(total // 12, total % 12 + 1)


def _check(name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=name)


def upgrade() -> None:
    # ---------- Historical positions (monthly partitions on fix_time) ----------
    op.create_table(
        "positions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("device_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("traccar_position_id", sa.BigInteger(), nullable=False),
        sa.Column("source", sa.Text(), server_default=sa.text("'traccar'"), nullable=False),
        sa.Column("fix_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("latitude", sa.Double(), nullable=False),
        sa.Column("longitude", sa.Double(), nullable=False),
        sa.Column("speed", sa.Double(), nullable=True),
        sa.Column("course", sa.Double(), nullable=True),
        sa.Column("altitude", sa.Double(), nullable=True),
        sa.Column("accuracy", sa.Double(), nullable=True),
        sa.Column("ignition", sa.Boolean(), nullable=True),
        sa.Column("motion", sa.Boolean(), nullable=True),
        sa.Column("battery_voltage", sa.Double(), nullable=True),
        sa.Column("external_power", sa.Boolean(), nullable=True),
        sa.Column(
            "attributes",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", "fix_time", name="pk_positions"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["companies.id"], name="fk_positions_tenant_id_companies", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "device_id"],
            ["gps_devices.tenant_id", "gps_devices.id"],
            name="fk_positions_device_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_positions_vehicle_tenant",
        ),
        _check("ck_positions_latitude_range", "latitude >= -90 AND latitude <= 90"),
        _check("ck_positions_longitude_range", "longitude >= -180 AND longitude <= 180"),
        _check("ck_positions_speed_non_negative", "speed IS NULL OR speed >= 0"),
        _check("ck_positions_course_range", "course IS NULL OR (course >= 0 AND course < 360)"),
        postgresql_partition_by="RANGE (fix_time)",
    )

    now = datetime.now(timezone.utc)
    current_month = _month_start(now.year, now.month)
    partition_tables: list[str] = []
    for offset in (-1, 0, 1, 2):
        start = _add_months(current_month, offset)
        end = _add_months(start, 1)
        table = f"positions_p{start:%Y%m}"
        op.execute(
            f"CREATE TABLE {table} PARTITION OF positions "
            f"FOR VALUES FROM ('{start.isoformat()}') TO ('{end.isoformat()}')"
        )
        partition_tables.append(table)
    # A default partition holds unexpected dates so ingestion never fails on a
    # missing future partition. Maintenance must split it before attaching new months.
    op.execute("CREATE TABLE positions_default PARTITION OF positions DEFAULT")
    partition_tables.append("positions_default")

    # RLS on a partitioned table applies to queries through the parent. A
    # partition queried directly needs its own RLS policy, so enable it on every
    # partition (including the default one and any partition added later).
    for table in partition_tables:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table} FOR ALL
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )

    op.execute(
        "CREATE UNIQUE INDEX uq_positions_dedupe ON positions "
        "(tenant_id, device_id, traccar_position_id, fix_time)"
    )
    op.execute(
        "CREATE INDEX ix_positions_tenant_device_fix ON positions (tenant_id, device_id, fix_time DESC)"
    )
    op.execute(
        "CREATE INDEX ix_positions_tenant_vehicle_fix ON positions (tenant_id, vehicle_id, fix_time DESC)"
    )

    # ---------- Latest valid position per device ----------
    op.create_table(
        "current_positions",
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("device_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("traccar_position_id", sa.BigInteger(), nullable=False),
        sa.Column("fix_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("latitude", sa.Double(), nullable=False),
        sa.Column("longitude", sa.Double(), nullable=False),
        sa.Column("speed", sa.Double(), nullable=True),
        sa.Column("course", sa.Double(), nullable=True),
        sa.Column("ignition", sa.Boolean(), nullable=True),
        sa.Column("motion", sa.Boolean(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'unknown'"), nullable=False),
        sa.Column("last_received_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "device_id", name="pk_current_positions"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_current_positions_tenant_id_companies",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "device_id"],
            ["gps_devices.tenant_id", "gps_devices.id"],
            name="fk_current_positions_device_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_current_positions_vehicle_tenant",
        ),
        _check("ck_current_positions_latitude_range", "latitude >= -90 AND latitude <= 90"),
        _check("ck_current_positions_longitude_range", "longitude >= -180 AND longitude <= 180"),
        _check("ck_current_positions_speed_non_negative", "speed IS NULL OR speed >= 0"),
        _check(
            "ck_current_positions_course_range",
            "course IS NULL OR (course >= 0 AND course < 360)",
        ),
        _check(
            "ck_current_positions_status_valid",
            "status IN ('moving', 'stopped', 'offline', 'unknown')",
        ),
    )
    op.create_index(
        "ix_current_positions_tenant_vehicle",
        "current_positions",
        ["tenant_id", "vehicle_id"],
    )

    # ---------- Row-Level Security: strict tenant scope ----------
    for table in ("positions", "current_positions"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table} FOR ALL
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )

    # ---------- Controlled cross-tenant device lookup for ingestion ----------
    # The runtime role has no tenant context while it reads from Traccar. These
    # SECURITY DEFINER functions return only the mapping needed to resolve a
    # Traccar device (or IMEI) to one tenant. They are owned by the migration
    # owner, filter archived devices, and expose no other columns.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_resolve_device_by_traccar_id(p_traccar_device_id bigint)
        RETURNS TABLE (device_id uuid, tenant_id uuid, device_status text)
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT g.id, g.tenant_id, g.status::text
            FROM public.gps_devices g
            WHERE g.traccar_device_id = p_traccar_device_id
              AND g.deleted_at IS NULL
            LIMIT 1
        $$
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_resolve_device_by_imei(p_imei text)
        RETURNS TABLE (device_id uuid, tenant_id uuid, device_status text)
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT g.id, g.tenant_id, g.status::text
            FROM public.gps_devices g
            WHERE g.imei = p_imei
              AND g.deleted_at IS NULL
            LIMIT 1
        $$
        """
    )
    for name, arg_type in RESOLVER_SIGNATURES:
        op.execute(f"REVOKE ALL ON FUNCTION {name}({arg_type}) FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {name}({arg_type}) TO {APP_ROLE}")


def downgrade() -> None:
    for name, arg_type in RESOLVER_SIGNATURES:
        op.execute(f"DROP FUNCTION IF EXISTS {name}({arg_type})")
    op.execute("DROP TABLE IF EXISTS current_positions")
    op.execute("DROP TABLE IF EXISTS positions CASCADE")
