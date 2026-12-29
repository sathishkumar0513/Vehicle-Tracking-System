"""Geofences: zones, per-vehicle inside/outside state and RLS.

Revision ID: 0012_geofences
Revises: 0011_report_sched_due
Create Date: 2026-12-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012_geofences"
down_revision = "0011_report_sched_due"
branch_labels = None
depends_on = None

APP_ROLE = "sajo_vts_app"


def upgrade() -> None:
    op.create_table(
        "geofences",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("shape_type", sa.String(length=20), server_default=sa.text("'circle'"), nullable=False),
        sa.Column("center_latitude", sa.Float(), nullable=True),
        sa.Column("center_longitude", sa.Float(), nullable=True),
        sa.Column("radius_m", sa.Float(), nullable=True),
        sa.Column("polygon", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_geofences"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_geofences_tenant_id_companies", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], name="fk_geofences_vehicle_id_vehicles", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_geofences_created_by_users", ondelete="SET NULL"),
        sa.CheckConstraint("shape_type IN ('circle', 'polygon')", name="ck_geofences_shape_type_valid"),
    )
    op.create_index("ix_geofences_tenant_id", "geofences", ["tenant_id"])
    op.create_index("ix_geofences_vehicle_id", "geofences", ["vehicle_id"])

    op.create_table(
        "geofence_states",
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("geofence_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("inside", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("tenant_id", "vehicle_id", "geofence_id", name="pk_geofence_states"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_geofence_states_tenant_id_companies", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["vehicle_id"], ["vehicles.id"], name="fk_geofence_states_vehicle_id_vehicles", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["geofence_id"], ["geofences.id"], name="fk_geofence_states_geofence_id_geofences", ondelete="CASCADE"),
    )

    for table in ("geofences", "geofence_states"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table} FOR ALL
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )


def downgrade() -> None:
    for table in ("geofence_states", "geofences"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
