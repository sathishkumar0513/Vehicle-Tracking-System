"""Trips: trip records, trip points, trip events + RLS.

Revision ID: 0004_trips
Revises: 0003_tracking
Create Date: 2026-12-24
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_trips"
down_revision = "0003_tracking"
branch_labels = None
depends_on = None


def _check(name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=name)


def upgrade() -> None:
    op.create_table(
        "trips",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("device_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status", sa.String(length=20), server_default=sa.text("'ongoing'"), nullable=False
        ),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("start_position_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("end_position_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("start_address", sa.Text(), nullable=True),
        sa.Column("end_address", sa.Text(), nullable=True),
        sa.Column("distance_km", sa.Double(), server_default=sa.text("0"), nullable=False),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("moving_seconds", sa.Integer(), nullable=True),
        sa.Column("stoppage_seconds", sa.Integer(), nullable=True),
        sa.Column("avg_speed_kmh", sa.Double(), nullable=True),
        sa.Column("max_speed_kmh", sa.Double(), nullable=True),
        sa.Column(
            "detection_meta",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_trips"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_trips_tenant_scope_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id"], ["companies.id"], name="fk_trips_tenant_id_companies", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_trips_vehicle_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "device_id"],
            ["gps_devices.tenant_id", "gps_devices.id"],
            name="fk_trips_device_tenant",
            ondelete="CASCADE",
        ),
        _check("ck_trips_status_valid", "status IN ('ongoing', 'completed', 'invalid')"),
        _check("ck_trips_distance_non_negative", "distance_km >= 0"),
        _check(
            "ck_trips_duration_non_negative",
            "duration_seconds IS NULL OR duration_seconds >= 0",
        ),
        _check(
            "ck_trips_moving_non_negative",
            "moving_seconds IS NULL OR moving_seconds >= 0",
        ),
        _check(
            "ck_trips_stoppage_non_negative",
            "stoppage_seconds IS NULL OR stoppage_seconds >= 0",
        ),
        _check("ck_trips_avg_speed_non_negative", "avg_speed_kmh IS NULL OR avg_speed_kmh >= 0"),
        _check("ck_trips_max_speed_non_negative", "max_speed_kmh IS NULL OR max_speed_kmh >= 0"),
        _check("ck_trips_end_after_start", "end_time IS NULL OR end_time >= start_time"),
    )
    op.execute("CREATE INDEX ix_trips_tenant_start ON trips (tenant_id, start_time DESC)")
    op.execute(
        "CREATE INDEX ix_trips_tenant_vehicle_start ON trips (tenant_id, vehicle_id, start_time DESC)"
    )
    op.execute("CREATE INDEX ix_trips_tenant_status ON trips (tenant_id, status)")
    # At most one ongoing trip per vehicle.
    op.execute(
        "CREATE UNIQUE INDEX uq_trips_ongoing_vehicle ON trips (vehicle_id) WHERE status = 'ongoing'"
    )

    op.create_table(
        "trip_points",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("position_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("fix_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("latitude", sa.Double(), nullable=False),
        sa.Column("longitude", sa.Double(), nullable=False),
        sa.Column("speed", sa.Double(), nullable=True),
        sa.Column("ignition", sa.Boolean(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_trip_points"),
        sa.UniqueConstraint("trip_id", "sequence", name="uq_trip_points_trip_sequence"),
        sa.UniqueConstraint("tenant_id", "position_id", name="uq_trip_points_tenant_position"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_trip_points_tenant_id_companies",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "trip_id"],
            ["trips.tenant_id", "trips.id"],
            name="fk_trip_points_trip_tenant",
            ondelete="CASCADE",
        ),
        _check("ck_trip_points_sequence_positive", "sequence >= 1"),
        _check("ck_trip_points_latitude_range", "latitude >= -90 AND latitude <= 90"),
        _check("ck_trip_points_longitude_range", "longitude >= -180 AND longitude <= 180"),
        _check("ck_trip_points_speed_non_negative", "speed IS NULL OR speed >= 0"),
    )
    op.execute("CREATE INDEX ix_trip_points_tenant_trip ON trip_points (tenant_id, trip_id)")

    op.create_table(
        "trip_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("event_type", sa.String(length=30), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("position_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.PrimaryKeyConstraint("id", name="pk_trip_events"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_trip_events_tenant_id_companies",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "trip_id"],
            ["trips.tenant_id", "trips.id"],
            name="fk_trip_events_trip_tenant",
            ondelete="CASCADE",
        ),
        _check(
            "ck_trip_events_type_valid",
            "event_type IN ('start', 'end', 'stop', 'overspeed', 'gps_gap', "
            "'ignition_on', 'ignition_off')",
        ),
    )
    op.execute(
        "CREATE INDEX ix_trip_events_tenant_trip_occurred "
        "ON trip_events (tenant_id, trip_id, occurred_at)"
    )

    # ---------- Row-Level Security: strict tenant scope ----------
    for table in ("trips", "trip_points", "trip_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table} FOR ALL
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS trip_events")
    op.execute("DROP TABLE IF EXISTS trip_points")
    op.execute("DROP TABLE IF EXISTS trips CASCADE")
