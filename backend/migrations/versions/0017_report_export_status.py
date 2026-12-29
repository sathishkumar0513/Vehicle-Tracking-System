"""Report exports: keep only completed and failed statuses.

Revision ID: 0017_report_export_status
Revises: 0016_export_cleanup_on_demand
Create Date: 2026-12-29
"""

from alembic import op

revision = "0017_report_export_status"
down_revision = "0016_export_cleanup_on_demand"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE report_exports SET status = 'failed' WHERE status IN ('queued', 'running')")
    op.execute("ALTER TABLE report_exports ALTER COLUMN status SET DEFAULT 'failed'")
    op.execute("ALTER TABLE report_exports DROP CONSTRAINT IF EXISTS ck_report_exports_status_valid")
    op.execute(
        "ALTER TABLE report_exports ADD CONSTRAINT ck_report_exports_status_valid "
        "CHECK (status IN ('completed', 'failed'))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE report_exports DROP CONSTRAINT IF EXISTS ck_report_exports_status_valid")
    op.execute(
        "ALTER TABLE report_exports ADD CONSTRAINT ck_report_exports_status_valid "
        "CHECK (status IN ('queued', 'running', 'completed', 'failed'))"
    )
    op.execute("ALTER TABLE report_exports ALTER COLUMN status SET DEFAULT 'queued'")