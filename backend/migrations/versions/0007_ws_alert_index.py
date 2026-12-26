"""Tracking WebSocket alert poll index.

Revision ID: 0007_ws_alert_index
Revises: 0006_alert_evaluation
Create Date: 2026-12-26
"""

from __future__ import annotations

from alembic import op

revision = "0007_ws_alert_index"
down_revision = "0006_alert_evaluation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX ix_alerts_tenant_vehicle_created "
        "ON alerts (tenant_id, vehicle_id, created_at)"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_alerts_tenant_vehicle_created")
