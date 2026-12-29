"""Report schedules: due-schedule lookup function for the worker.

Revision ID: 0011_report_sched_due
Revises: 0010_reports_export_schedules
Create Date: 2026-12-28
"""

from __future__ import annotations

from alembic import op

revision = "0011_report_sched_due"
down_revision = "0010_reports_export_schedules"
branch_labels = None
depends_on = None

APP_ROLE = "sajo_vts_app"


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_list_due_report_schedules()
        RETURNS TABLE (schedule_id uuid, tenant_id uuid)
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT s.id, s.tenant_id
            FROM public.report_schedules s
            JOIN public.companies c ON c.id = s.tenant_id
            WHERE s.is_active
              AND s.next_run_at <= now()
              AND c.deleted_at IS NULL
              AND c.status = 'active'
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION app_list_due_report_schedules() FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION app_list_due_report_schedules() TO {APP_ROLE}")


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_list_due_report_schedules()")
