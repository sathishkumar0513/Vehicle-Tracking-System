"""Alerts foundation: alert rules and alerts + RLS.

Revision ID: 0005_alerts
Revises: 0004_trips
Create Date: 2026-12-26
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_alerts"
down_revision = "0004_trips"
branch_labels = None
depends_on = None

ALERT_TYPES_SQL = (
    "'overspeed', 'offline', 'ignition_on', 'ignition_off', 'geofence_entry', "
    "'geofence_exit', 'power_disconnect', 'device_online', 'emergency', 'unusual_stoppage'"
)
SEVERITIES_SQL = "'low', 'medium', 'high', 'critical'"
STATUSES_SQL = "'open', 'acknowledged', 'resolved'"


def _check(name: str, condition: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(condition, name=name)


def upgrade() -> None:
    # ---------- Alert rules ----------
    op.create_table(
        "alert_rules",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("alert_type", sa.String(length=30), nullable=False),
        sa.Column(
            "severity",
            sa.String(length=20),
            server_default=sa.text("'medium'"),
            nullable=False,
        ),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "threshold",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "cooldown_seconds",
            sa.Integer(),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            server_default=sa.text("true"),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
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
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_alert_rules"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_alert_rules_tenant_scope_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_alert_rules_tenant_id_companies",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_alert_rules_vehicle_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_alert_rules_created_by_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["updated_by"],
            ["users.id"],
            name="fk_alert_rules_updated_by_users",
            ondelete="SET NULL",
        ),
        _check("ck_alert_rules_type_valid", f"alert_type IN ({ALERT_TYPES_SQL})"),
        _check("ck_alert_rules_severity_valid", f"severity IN ({SEVERITIES_SQL})"),
        _check(
            "ck_alert_rules_cooldown_range",
            "cooldown_seconds >= 0 AND cooldown_seconds <= 604800",
        ),
        _check("ck_alert_rules_threshold_object", "jsonb_typeof(threshold) = 'object'"),
        _check("ck_alert_rules_name_not_blank", "length(btrim(name)) > 0"),
    )
    # Rule names are unique per company among non-deleted rules (case-insensitive).
    op.execute(
        "CREATE UNIQUE INDEX uq_alert_rules_tenant_name_active "
        "ON alert_rules (tenant_id, lower(name)) WHERE deleted_at IS NULL"
    )
    op.execute(
        "CREATE INDEX ix_alert_rules_tenant_active ON alert_rules (tenant_id, is_active)"
    )
    op.execute(
        "CREATE INDEX ix_alert_rules_tenant_vehicle ON alert_rules (tenant_id, vehicle_id)"
    )
    op.execute(
        "CREATE INDEX ix_alert_rules_tenant_type ON alert_rules (tenant_id, alert_type)"
    )

    # ---------- Alerts ----------
    op.create_table(
        "alerts",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("device_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("trip_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("rule_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("alert_type", sa.String(length=30), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'open'"),
            nullable=False,
        ),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("position_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("acknowledged_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.PrimaryKeyConstraint("id", name="pk_alerts"),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_alerts_tenant_id_companies",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_alerts_vehicle_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "device_id"],
            ["gps_devices.tenant_id", "gps_devices.id"],
            name="fk_alerts_device_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "trip_id"],
            ["trips.tenant_id", "trips.id"],
            name="fk_alerts_trip_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["alert_rules.tenant_id", "alert_rules.id"],
            name="fk_alerts_rule_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["acknowledged_by"],
            ["users.id"],
            name="fk_alerts_acknowledged_by_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["resolved_by"],
            ["users.id"],
            name="fk_alerts_resolved_by_users",
            ondelete="SET NULL",
        ),
        _check("ck_alerts_type_valid", f"alert_type IN ({ALERT_TYPES_SQL})"),
        _check("ck_alerts_severity_valid", f"severity IN ({SEVERITIES_SQL})"),
        _check("ck_alerts_status_valid", f"status IN ({STATUSES_SQL})"),
        _check("ck_alerts_details_object", "jsonb_typeof(details) = 'object'"),
        _check(
            "ck_alerts_acknowledged_has_time",
            "status <> 'acknowledged' OR acknowledged_at IS NOT NULL",
        ),
        _check(
            "ck_alerts_resolved_has_time",
            "status <> 'resolved' OR resolved_at IS NOT NULL",
        ),
    )
    op.execute(
        "CREATE INDEX ix_alerts_tenant_occurred "
        "ON alerts (tenant_id, occurred_at DESC)"
    )
    op.execute(
        "CREATE INDEX ix_alerts_tenant_status_occurred "
        "ON alerts (tenant_id, status, occurred_at DESC)"
    )
    op.execute(
        "CREATE INDEX ix_alerts_tenant_vehicle_occurred "
        "ON alerts (tenant_id, vehicle_id, occurred_at DESC)"
    )
    op.execute(
        "CREATE INDEX ix_alerts_tenant_type_occurred "
        "ON alerts (tenant_id, alert_type, occurred_at DESC)"
    )
    op.execute("CREATE INDEX ix_alerts_tenant_rule ON alerts (tenant_id, rule_id)")

    # ---------- Row-Level Security: strict tenant scope ----------
    for table in ("alert_rules", "alerts"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table} FOR ALL
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS alerts CASCADE")
    op.execute("DROP TABLE IF EXISTS alert_rules CASCADE")
