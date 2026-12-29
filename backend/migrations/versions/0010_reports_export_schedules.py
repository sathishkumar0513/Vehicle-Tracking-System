"""Reports: export jobs and scheduled reports.

Revision ID: 0010_reports_export_schedules
Revises: 0009_drivers
Create Date: 2026-12-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0010_reports_export_schedules"
down_revision = "0009_drivers"
branch_labels = None
depends_on = None

APP_ROLE = "sajo_vts_app"


def upgrade() -> None:
    op.create_table(
        "report_exports",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("requested_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("report_type", sa.String(length=50), nullable=False),
        sa.Column("format", sa.String(length=10), server_default=sa.text("'csv'"), nullable=False),
        sa.Column("parameters", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'queued'"), nullable=False),
        sa.Column("file_path", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_report_exports"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_report_exports_tenant_id_companies", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by"], ["users.id"], name="fk_report_exports_requested_by_users", ondelete="SET NULL"),
        sa.CheckConstraint("status IN ('queued', 'running', 'completed', 'failed')", name="ck_report_exports_status_valid"),
        sa.CheckConstraint("format IN ('csv', 'json')", name="ck_report_exports_format_valid"),
    )
    op.create_index("ix_report_exports_tenant_id", "report_exports", ["tenant_id"])
    op.create_index("ix_report_exports_status", "report_exports", ["status"])

    op.create_table(
        "report_schedules",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("report_type", sa.String(length=50), nullable=False),
        sa.Column("parameters", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("format", sa.String(length=10), server_default=sa.text("'csv'"), nullable=False),
        sa.Column("frequency", sa.String(length=20), server_default=sa.text("'daily'"), nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default=sa.text("'UTC'"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_report_schedules"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_report_schedules_tenant_id_companies", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_report_schedules_created_by_users", ondelete="SET NULL"),
        sa.CheckConstraint("frequency IN ('daily', 'weekly', 'monthly')", name="ck_report_schedules_frequency_valid"),
        sa.CheckConstraint("format IN ('csv', 'json')", name="ck_report_schedules_format_valid"),
    )
    op.create_index("ix_report_schedules_tenant_id", "report_schedules", ["tenant_id"])
    op.create_index("ix_report_schedules_next_run_at", "report_schedules", ["next_run_at"])

    for table in ("report_exports", "report_schedules"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table} FOR ALL
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )


def downgrade() -> None:
    for table in ("report_schedules", "report_exports"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
