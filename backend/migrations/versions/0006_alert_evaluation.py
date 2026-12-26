"""Alert evaluation support: offline tenant list function and cooldown index.

Revision ID: 0006_alert_evaluation
Revises: 0005_alerts
Create Date: 2026-12-26
"""

from __future__ import annotations

from alembic import op

revision = "0006_alert_evaluation"
down_revision = "0005_alerts"
branch_labels = None
depends_on = None

APP_ROLE = "sajo_vts_app"


def upgrade() -> None:
    op.execute(
        "CREATE INDEX ix_alerts_tenant_rule_vehicle_occurred "
        "ON alerts (tenant_id, rule_id, vehicle_id, occurred_at DESC)"
    )
    # The offline scan worker has no tenant context while it finds companies
    # to check. This function lists only active companies that have an active
    # offline rule and returns no tenant data.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_list_offline_rule_tenants()
        RETURNS TABLE (tenant_id uuid)
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT DISTINCT r.tenant_id
            FROM public.alert_rules r
            JOIN public.companies c ON c.id = r.tenant_id
            WHERE r.alert_type = 'offline'
              AND r.is_active
              AND r.deleted_at IS NULL
              AND c.deleted_at IS NULL
              AND c.status = 'active'
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION app_list_offline_rule_tenants() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION app_list_offline_rule_tenants() TO {APP_ROLE}")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_list_offline_rule_tenants()")
    op.execute("DROP INDEX IF EXISTS ix_alerts_tenant_rule_vehicle_occurred")
