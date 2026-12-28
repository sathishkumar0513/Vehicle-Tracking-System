"""Alert notifications, delivery logs and stoppage/power state columns.

Revision ID: 0008_alert_notifications
Revises: 0007_ws_alert_index
Create Date: 2026-12-28
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008_alert_notifications"
down_revision = "0007_ws_alert_index"
branch_labels = None
depends_on = None

APP_ROLE = "sajo_vts_app"
CHANNELS_SQL = "'in_app', 'email', 'sms', 'whatsapp'"


def _check(name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=name)


def upgrade() -> None:
    # ---------- Position state for stoppage and power transitions ----------
    op.add_column(
        "current_positions", sa.Column("external_power", sa.Boolean(), nullable=True)
    )
    op.add_column(
        "current_positions",
        sa.Column("stopped_since", sa.DateTime(timezone=True), nullable=True),
    )
    op.execute(
        "CREATE INDEX ix_current_positions_tenant_status_stopped "
        "ON current_positions (tenant_id, status, stopped_since) "
        "WHERE status = 'stopped'"
    )

    # Needed for composite tenant foreign keys from notification tables.
    op.create_unique_constraint(
        "uq_alerts_tenant_scope_id", "alerts", ["tenant_id", "id"]
    )

    # ---------- Notifications ----------
    op.create_table(
        "notifications",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("alert_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column(
            "attempts", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_notifications"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_notifications_tenant_scope_id"),
        sa.UniqueConstraint(
            "tenant_id", "alert_id", "channel", name="uq_notifications_alert_channel"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_notifications_tenant_id_companies",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "alert_id"],
            ["alerts.tenant_id", "alerts.id"],
            name="fk_notifications_alert_tenant",
            ondelete="CASCADE",
        ),
        _check("ck_notifications_channel_valid", f"channel IN ({CHANNELS_SQL})"),
        _check(
            "ck_notifications_status_valid",
            "status IN ('pending', 'sent', 'failed')",
        ),
        _check("ck_notifications_attempts_non_negative", "attempts >= 0"),
        _check(
            "ck_notifications_sent_has_time",
            "status <> 'sent' OR sent_at IS NOT NULL",
        ),
        _check(
            "ck_notifications_failed_has_error",
            "status <> 'failed' OR last_error IS NOT NULL",
        ),
    )
    op.execute(
        "CREATE INDEX ix_notifications_tenant_status "
        "ON notifications (tenant_id, status, created_at)"
    )
    op.execute(
        "CREATE INDEX ix_notifications_tenant_alert "
        "ON notifications (tenant_id, alert_id)"
    )

    # ---------- Notification delivery logs ----------
    op.create_table(
        "notification_delivery_logs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("notification_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("channel", sa.String(length=20), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("provider_message_id", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_notification_delivery_logs"),
        sa.UniqueConstraint(
            "tenant_id", "notification_id", "attempt", name="uq_delivery_logs_attempt"
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_delivery_logs_tenant_id_companies",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "notification_id"],
            ["notifications.tenant_id", "notifications.id"],
            name="fk_delivery_logs_notification_tenant",
            ondelete="CASCADE",
        ),
        _check("ck_delivery_logs_channel_valid", f"channel IN ({CHANNELS_SQL})"),
        _check(
            "ck_delivery_logs_status_valid", "status IN ('succeeded', 'failed')"
        ),
        _check("ck_delivery_logs_attempt_positive", "attempt >= 1"),
        _check(
            "ck_delivery_logs_success_no_error",
            "status <> 'succeeded' OR error IS NULL",
        ),
        _check(
            "ck_delivery_logs_failure_has_error",
            "status <> 'failed' OR error IS NOT NULL",
        ),
    )
    op.execute(
        "CREATE INDEX ix_delivery_logs_tenant_notification "
        "ON notification_delivery_logs (tenant_id, notification_id, attempted_at)"
    )

    # ---------- Row-Level Security: strict tenant scope ----------
    for table in ("notifications", "notification_delivery_logs"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table} FOR ALL
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )

    # ---------- Worker lookup functions ----------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_list_stoppage_rule_tenants()
        RETURNS TABLE (tenant_id uuid)
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT DISTINCT r.tenant_id
            FROM public.alert_rules r
            JOIN public.companies c ON c.id = r.tenant_id
            WHERE r.alert_type = 'unusual_stoppage'
              AND r.is_active
              AND r.deleted_at IS NULL
              AND c.deleted_at IS NULL
              AND c.status = 'active'
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION app_list_stoppage_rule_tenants() FROM PUBLIC")
    op.execute(
        f"GRANT EXECUTE ON FUNCTION app_list_stoppage_rule_tenants() TO {APP_ROLE}"
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_list_pending_notification_tenants()
        RETURNS TABLE (tenant_id uuid)
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = public, pg_temp
        AS $$
            SELECT DISTINCT n.tenant_id
            FROM public.notifications n
            JOIN public.companies c ON c.id = n.tenant_id
            WHERE n.status = 'pending'
              AND c.deleted_at IS NULL
              AND c.status = 'active'
        $$
        """
    )
    op.execute(
        "REVOKE ALL ON FUNCTION app_list_pending_notification_tenants() FROM PUBLIC"
    )
    op.execute(
        f"GRANT EXECUTE ON FUNCTION app_list_pending_notification_tenants() TO {APP_ROLE}"
    )


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS app_list_pending_notification_tenants()")
    op.execute("DROP FUNCTION IF EXISTS app_list_stoppage_rule_tenants()")
    op.execute("DROP TABLE IF EXISTS notification_delivery_logs CASCADE")
    op.execute("DROP TABLE IF EXISTS notifications CASCADE")
    op.execute(
        "ALTER TABLE alerts DROP CONSTRAINT IF EXISTS uq_alerts_tenant_scope_id"
    )
    op.execute("DROP INDEX IF EXISTS ix_current_positions_tenant_status_stopped")
    op.drop_column("current_positions", "stopped_since")
    op.drop_column("current_positions", "external_power")
