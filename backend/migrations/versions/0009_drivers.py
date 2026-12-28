"""Drivers: driver profiles + RLS.

Revision ID: 0009_drivers
Revises: 0008_alert_notifications_and_stoppage
Create Date: 2026-12-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009_drivers"
down_revision = "0008_alert_notifications"
branch_labels = None
depends_on = None

APP_ROLE = "sajo_vts_app"


def upgrade() -> None:
    op.create_table(
        "drivers",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("license_number", sa.String(length=64), nullable=True),
        sa.Column("license_expiry", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_drivers"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_drivers_tenant_id_id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_drivers_tenant_id_companies", ondelete="CASCADE"),
        sa.CheckConstraint("status IN ('active', 'inactive')", name="ck_drivers_status_valid"),
    )
    op.create_index(
        "uq_drivers_tenant_license_active",
        "drivers",
        ["tenant_id", "license_number"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL AND license_number IS NOT NULL"),
    )
    op.create_index("ix_drivers_tenant_id", "drivers", ["tenant_id"])

    op.execute("ALTER TABLE drivers ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY drivers_tenant_isolation ON drivers FOR ALL
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS drivers CASCADE")