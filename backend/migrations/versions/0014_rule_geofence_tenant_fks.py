"""Alert rule geofence scope: tenant-scoped foreign keys.

Revision ID: 0014_rule_geofence_tenant_fks
Revises: 0013_rule_geofence_scope
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op

revision = "0014_rule_geofence_tenant_fks"
down_revision = "0013_rule_geofence_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_geofences_tenant_scope_id", "geofences", ["tenant_id", "id"]
    )
    op.drop_constraint(
        "fk_alert_rule_geofences_rule_id_alert_rules",
        "alert_rule_geofences",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_alert_rule_geofences_geofence_id_geofences",
        "alert_rule_geofences",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_alert_rule_geofences_tenant_rule",
        "alert_rule_geofences",
        "alert_rules",
        ["tenant_id", "rule_id"],
        ["tenant_id", "id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_alert_rule_geofences_tenant_geofence",
        "alert_rule_geofences",
        "geofences",
        ["tenant_id", "geofence_id"],
        ["tenant_id", "id"],
        ondelete="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_alert_rule_geofences_tenant_geofence",
        "alert_rule_geofences",
        type_="foreignkey",
    )
    op.drop_constraint(
        "fk_alert_rule_geofences_tenant_rule",
        "alert_rule_geofences",
        type_="foreignkey",
    )
    op.create_foreign_key(
        "fk_alert_rule_geofences_rule_id_alert_rules",
        "alert_rule_geofences",
        "alert_rules",
        ["rule_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_alert_rule_geofences_geofence_id_geofences",
        "alert_rule_geofences",
        "geofences",
        ["geofence_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint(
        "uq_geofences_tenant_scope_id", "geofences", type_="unique"
    )
