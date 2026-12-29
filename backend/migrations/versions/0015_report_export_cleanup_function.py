"""Report exports: list tenants with expired files or old export rows.

Revision ID: 0015_export_cleanup_fn
Revises: 0014_rule_geofence_tenant_fks
Create Date: 2026-12-29
"""

from __future__ import annotations

from alembic import op

revision = "0015_export_cleanup_fn"
down_revision = "0014_rule_geofence_tenant_fks"
branch_labels = None
depends_on = None

APP_ROLE = "sajo_vts_app"


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_list_report_export_cleanup_tenants(
            p_expired_before timestamptz,
            p_created_before timestamptz
        )
        RETURNS TABLE (tenant_id uuid)
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT DISTINCT e.tenant_id
            FROM public.report_exports e
            WHERE (
                e.file_path IS NOT NULL
                AND e.expires_at IS NOT NULL
                AND e.expires_at <= p_expired_before
            )
            OR e.created_at < p_created_before
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION app_list_report_export_cleanup_tenants(timestamptz, timestamptz) FROM PUBLIC")
    op.execute(
        f"GRANT EXECUTE ON FUNCTION app_list_report_export_cleanup_tenants(timestamptz, timestamptz) TO {APP_ROLE}"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_list_report_export_cleanup_tenants(timestamptz, timestamptz)")
