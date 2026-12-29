"""Alert rule geofence scope: chosen geofences per rule + RLS.

Revision ID: 0013_rule_geofence_scope
Revises: 0012_geofences
Create Date: 2026-12-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013_rule_geofence_scope"
down_revision = "0012_geofences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "alert_rule_geofences",
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("rule_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("geofence_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.PrimaryKeyConstraint(
            "tenant_id", "rule_id", "geofence_id", name="pk_alert_rule_geofences"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_alert_rule_geofences_tenant_id_companies",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["rule_id"],
            ["alert_rules.id"],
            name="fk_alert_rule_geofences_rule_id_alert_rules",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["geofence_id"],
            ["geofences.id"],
            name="fk_alert_rule_geofences_geofence_id_geofences",
            ondelete="CASCADE",
        ),
    )
    op.execute("ALTER TABLE alert_rule_geofences ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY alert_rule_geofences_tenant_isolation ON alert_rule_geofences FOR ALL
        USING (tenant_id = app_current_tenant_id())
        WITH CHECK (tenant_id = app_current_tenant_id())
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS alert_rule_geofences CASCADE")
