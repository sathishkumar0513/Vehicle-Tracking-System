"""Report exports: remove scheduled cleanup database function.

Revision ID: 0016_export_cleanup_on_demand
Revises: 0015_export_cleanup_fn
Create Date: 2026-12-29
"""

from alembic import op

revision = "0016_export_cleanup_on_demand"
down_revision = "0015_export_cleanup_fn"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_list_report_export_cleanup_tenants(timestamptz, timestamptz)")


def downgrade() -> None:
    pass