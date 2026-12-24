"""Identity, tenancy, memberships, roles and RLS policies.

Revision ID: 0001_identity_tenancy
Revises:
Create Date: 2026-12-24
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_identity_tenancy"
down_revision = None
branch_labels = None
depends_on = None

APP_ROLE = "sajo_vts_app"

# Frozen seed data for this revision. Do not import live app constants here.
ROLE_SEED: list[tuple[str, str, str]] = [
    ("super_admin", "SAJO Super Admin", "Platform administration. No tenant data access by default."),
    ("company_admin", "Company Admin", "Full control inside the company."),
    ("fleet_manager", "Fleet Manager", "Manage vehicles, drivers, trips, alerts and reports."),
    ("dispatcher", "Dispatcher", "Monitor live vehicles and manage permitted trip operations."),
    ("viewer", "Viewer", "Read-only access to company data."),
]

PERMISSION_SEED: list[tuple[str, str, str, str]] = [
    ("company.read", "company", "read", "View company profile and settings"),
    ("company.manage", "company", "manage", "Update company profile and settings"),
    ("users.read", "users", "read", "View company users"),
    ("users.invite", "users", "invite", "Invite or add users to the company"),
    ("users.update", "users", "update", "Update company users and roles"),
    ("users.remove", "users", "remove", "Remove users from the company"),
    ("roles.read", "roles", "read", "View roles and permissions"),
    ("vehicles.read", "vehicles", "read", "View vehicles"),
    ("vehicles.manage", "vehicles", "manage", "Create, update and archive vehicles"),
    ("devices.read", "devices", "read", "View GPS devices"),
    ("devices.manage", "devices", "manage", "Register and update GPS devices"),
    ("devices.assign", "devices", "assign", "Assign and unassign GPS devices"),
    ("drivers.read", "drivers", "read", "View drivers"),
    ("drivers.manage", "drivers", "manage", "Create, update and archive drivers"),
    ("trips.read", "trips", "read", "View trips"),
    ("trips.manage", "trips", "manage", "Manage trip operations"),
    ("tracking.read", "tracking", "read", "View live and historical tracking"),
    ("geofences.read", "geofences", "read", "View geofences"),
    ("geofences.manage", "geofences", "manage", "Create, update and delete geofences"),
    ("alerts.read", "alerts", "read", "View alerts and rules"),
    ("alerts.manage", "alerts", "manage", "Acknowledge alerts and manage rules"),
    ("reports.read", "reports", "read", "View reports"),
    ("reports.export", "reports", "export", "Export reports"),
    ("subscription.read", "subscription", "read", "View subscription and invoices"),
    ("subscription.manage", "subscription", "manage", "Manage subscription"),
    ("audit.read", "audit", "read", "View audit logs"),
    ("platform.companies.read", "platform.companies", "read", "List and view all companies"),
    ("platform.companies.create", "platform.companies", "create", "Create companies"),
    ("platform.companies.manage", "platform.companies", "manage", "Activate and deactivate companies"),
    ("platform.health.read", "platform.health", "read", "View platform health"),
]

ROLE_PERMISSION_MAP: dict[str, tuple[str, ...]] = {
    "super_admin": tuple(code for code, *_ in PERMISSION_SEED if code.startswith("platform.")),
    "company_admin": (
        "company.read",
        "company.manage",
        "users.read",
        "users.invite",
        "users.update",
        "users.remove",
        "roles.read",
        "vehicles.read",
        "vehicles.manage",
        "devices.read",
        "devices.manage",
        "devices.assign",
        "drivers.read",
        "drivers.manage",
        "trips.read",
        "trips.manage",
        "tracking.read",
        "geofences.read",
        "geofences.manage",
        "alerts.read",
        "alerts.manage",
        "reports.read",
        "reports.export",
        "subscription.read",
        "subscription.manage",
        "audit.read",
    ),
    "fleet_manager": (
        "vehicles.read",
        "vehicles.manage",
        "devices.read",
        "drivers.read",
        "drivers.manage",
        "trips.read",
        "trips.manage",
        "tracking.read",
        "geofences.read",
        "geofences.manage",
        "alerts.read",
        "alerts.manage",
        "reports.read",
        "reports.export",
    ),
    "dispatcher": (
        "vehicles.read",
        "drivers.read",
        "trips.read",
        "trips.manage",
        "tracking.read",
        "geofences.read",
        "alerts.read",
    ),
    "viewer": (
        "vehicles.read",
        "trips.read",
        "tracking.read",
        "alerts.read",
        "reports.read",
    ),
}


def seed_uuid(kind: str, code: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"https://sajo-vts.local/seed/{kind}/{code}")


def upgrade() -> None:
    # ---------- Tables ----------
    op.create_table(
        "companies",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default=sa.text("'Asia/Kolkata'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_companies"),
        sa.UniqueConstraint("code", name="uq_companies_code"),
        sa.CheckConstraint("status IN ('active', 'suspended', 'inactive')", name="ck_companies_status_valid"),
    )

    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("full_name", sa.String(length=200), nullable=False),
        sa.Column("phone", sa.String(length=40), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("is_platform_admin", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failed_login_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
    )
    op.create_index("uq_users_email_lower", "users", [sa.text("lower(email)")], unique=True)

    op.create_table(
        "roles",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("is_system", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_roles"),
        sa.UniqueConstraint("code", name="uq_roles_code"),
    )

    op.create_table(
        "permissions",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("code", sa.String(length=100), nullable=False),
        sa.Column("resource", sa.String(length=50), nullable=False),
        sa.Column("action", sa.String(length=50), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_permissions"),
        sa.UniqueConstraint("code", name="uq_permissions_code"),
    )

    op.create_table(
        "role_permissions",
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("permission_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("role_id", "permission_id", name="pk_role_permissions"),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], name="fk_role_permissions_role_id_roles", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["permission_id"], ["permissions.id"], name="fk_role_permissions_permission_id_permissions", ondelete="CASCADE"
        ),
    )

    op.create_table(
        "memberships",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("role_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column("invited_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_memberships"),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_memberships_tenant_user"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_memberships_tenant_id_companies", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_memberships_user_id_users", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["role_id"], ["roles.id"], name="fk_memberships_role_id_roles"),
        sa.ForeignKeyConstraint(["invited_by"], ["users.id"], name="fk_memberships_invited_by_users", ondelete="SET NULL"),
        sa.CheckConstraint(
            "status IN ('active', 'invited', 'suspended', 'removed')", name="ck_memberships_status_valid"
        ),
    )
    op.create_index("ix_memberships_tenant_id", "memberships", ["tenant_id"])
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"])

    op.create_table(
        "company_settings",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("timezone", sa.String(length=64), server_default=sa.text("'Asia/Kolkata'"), nullable=False),
        sa.Column("distance_unit", sa.String(length=10), server_default=sa.text("'km'"), nullable=False),
        sa.Column("speed_unit", sa.String(length=10), server_default=sa.text("'kmh'"), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default=sa.text("'INR'"), nullable=False),
        sa.Column("offline_threshold_minutes", sa.Integer(), server_default=sa.text("15"), nullable=False),
        sa.Column("overspeed_threshold_kmh", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("stoppage_threshold_minutes", sa.Integer(), server_default=sa.text("10"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_company_settings"),
        sa.UniqueConstraint("tenant_id", name="uq_company_settings_tenant_id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_company_settings_tenant_id_companies", ondelete="CASCADE"),
    )

    op.create_table(
        "refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("family_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("replaced_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_refresh_tokens"),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_refresh_tokens_user_id_users", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_refresh_tokens_tenant_id_companies", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["replaced_by"], ["refresh_tokens.id"], name="fk_refresh_tokens_replaced_by_refresh_tokens", ondelete="SET NULL"),
    )
    op.create_index("ix_refresh_tokens_user_family", "refresh_tokens", ["user_id", "family_id"])
    op.create_index("ix_refresh_tokens_expires_at", "refresh_tokens", ["expires_at"])

    op.create_table(
        "login_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("email_attempted", sa.String(length=255), nullable=False),
        sa.Column("result", sa.String(length=20), nullable=False),
        sa.Column("failure_reason", sa.String(length=50), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_login_history"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_login_history_tenant_id_companies", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_login_history_user_id_users", ondelete="SET NULL"),
    )
    op.create_index("ix_login_history_email_created", "login_history", ["email_attempted", "created_at"])
    op.create_index("ix_login_history_user_created", "login_history", ["user_id", "created_at"])

    op.create_table(
        "security_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("event_type", sa.String(length=50), nullable=False),
        sa.Column("severity", sa.String(length=20), server_default=sa.text("'medium'"), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("details", postgresql.JSONB(astext_type=sa.Text()), server_default=sa.text("'{}'::jsonb"), nullable=False),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_security_events"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_security_events_tenant_id_companies", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], name="fk_security_events_user_id_users", ondelete="SET NULL"),
    )
    op.create_index("ix_security_events_type_created", "security_events", ["event_type", "created_at"])

    op.create_table(
        "audit_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("actor_user_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.String(length=100), nullable=False),
        sa.Column("resource_type", sa.String(length=50), nullable=False),
        sa.Column("resource_id", sa.String(length=64), nullable=True),
        sa.Column("before", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("after", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("ip_address", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_audit_logs"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_audit_logs_tenant_id_companies", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], name="fk_audit_logs_actor_user_id_users", ondelete="SET NULL"),
    )
    op.create_index("ix_audit_logs_tenant_created", "audit_logs", ["tenant_id", "created_at"])
    op.create_index("ix_audit_logs_resource", "audit_logs", ["resource_type", "resource_id"])

    # ---------- Seed system roles, permissions and mappings ----------
    roles_table = sa.table(
        "roles",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.Text),
        sa.column("is_system", sa.Boolean),
    )
    op.bulk_insert(
        roles_table,
        [
            {
                "id": seed_uuid("role", code),
                "code": code,
                "name": name,
                "description": description,
                "is_system": True,
            }
            for code, name, description in ROLE_SEED
        ],
    )

    permissions_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("resource", sa.String),
        sa.column("action", sa.String),
        sa.column("description", sa.Text),
    )
    op.bulk_insert(
        permissions_table,
        [
            {
                "id": seed_uuid("permission", code),
                "code": code,
                "resource": resource,
                "action": action,
                "description": description,
            }
            for code, resource, action, description in PERMISSION_SEED
        ],
    )

    role_permissions_table = sa.table(
        "role_permissions",
        sa.column("role_id", postgresql.UUID(as_uuid=True)),
        sa.column("permission_id", postgresql.UUID(as_uuid=True)),
    )
    op.bulk_insert(
        role_permissions_table,
        [
            {
                "role_id": seed_uuid("role", role_code),
                "permission_id": seed_uuid("permission", perm_code),
            }
            for role_code, perm_codes in ROLE_PERMISSION_MAP.items()
            for perm_code in perm_codes
        ],
    )

    # ---------- RLS helper functions ----------
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_current_tenant_id() RETURNS uuid
        LANGUAGE sql STABLE AS $$
            SELECT NULLIF(current_setting('app.tenant_id', true), '')::uuid
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_current_user_id() RETURNS uuid
        LANGUAGE sql STABLE AS $$
            SELECT NULLIF(current_setting('app.user_id', true), '')::uuid
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_is_platform_admin() RETURNS boolean
        LANGUAGE sql STABLE AS $$
            SELECT COALESCE(current_setting('app.is_platform_admin', true), '') = 'on'
        $$;
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_login_email() RETURNS text
        LANGUAGE sql STABLE AS $$
            SELECT NULLIF(current_setting('app.login_email', true), '')
        $$;
        """
    )
    for fn in (
        "app_current_tenant_id()",
        "app_current_user_id()",
        "app_is_platform_admin()",
        "app_login_email()",
    ):
        op.execute(f"REVOKE ALL ON FUNCTION {fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {fn} TO {APP_ROLE}")

    # ---------- Row-Level Security ----------
    # RLS is ENABLED (not FORCED). The runtime role sajo_vts_app is not the
    # table owner and has no BYPASSRLS, so every runtime query is filtered.
    # The owner role (migrations/tests) bypasses policies by ownership.

    op.execute("ALTER TABLE companies ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY companies_select ON companies FOR SELECT USING (
            id = app_current_tenant_id()
            OR app_is_platform_admin()
            OR EXISTS (
                SELECT 1 FROM memberships m
                WHERE m.tenant_id = companies.id
                  AND m.user_id = app_current_user_id()
                  AND m.deleted_at IS NULL
            )
        )
        """
    )
    op.execute("CREATE POLICY companies_insert ON companies FOR INSERT WITH CHECK (app_is_platform_admin())")
    op.execute(
        """
        CREATE POLICY companies_update ON companies FOR UPDATE USING (
            id = app_current_tenant_id() OR app_is_platform_admin()
        ) WITH CHECK (
            id = app_current_tenant_id() OR app_is_platform_admin()
        )
        """
    )

    user_visibility = """
        id = app_current_user_id()
        OR app_is_platform_admin()
        OR lower(email) = lower(app_login_email())
        OR EXISTS (
            SELECT 1 FROM memberships m
            WHERE m.user_id = users.id
              AND m.tenant_id = app_current_tenant_id()
              AND m.deleted_at IS NULL
        )
    """
    op.execute("ALTER TABLE users ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY users_select ON users FOR SELECT USING ({user_visibility})")
    op.execute(
        """
        CREATE POLICY users_insert ON users FOR INSERT WITH CHECK (
            app_is_platform_admin()
            OR (app_current_tenant_id() IS NOT NULL AND app_current_user_id() IS NOT NULL)
        )
        """
    )
    op.execute(
        f"CREATE POLICY users_update ON users FOR UPDATE USING ({user_visibility}) WITH CHECK ({user_visibility})"
    )

    op.execute("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY memberships_select ON memberships FOR SELECT USING (
            tenant_id = app_current_tenant_id()
            OR app_is_platform_admin()
            OR user_id = app_current_user_id()
        )
        """
    )
    op.execute(
        """
        CREATE POLICY memberships_insert ON memberships FOR INSERT WITH CHECK (
            tenant_id = app_current_tenant_id() OR app_is_platform_admin()
        )
        """
    )
    op.execute(
        """
        CREATE POLICY memberships_update ON memberships FOR UPDATE USING (
            tenant_id = app_current_tenant_id() OR app_is_platform_admin()
        ) WITH CHECK (
            tenant_id = app_current_tenant_id() OR app_is_platform_admin()
        )
        """
    )

    op.execute("ALTER TABLE company_settings ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY company_settings_all ON company_settings FOR ALL USING (
            tenant_id = app_current_tenant_id() OR app_is_platform_admin()
        ) WITH CHECK (
            tenant_id = app_current_tenant_id() OR app_is_platform_admin()
        )
        """
    )

    op.execute("ALTER TABLE refresh_tokens ENABLE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY refresh_tokens_all ON refresh_tokens FOR ALL USING (
            user_id = app_current_user_id() OR app_is_platform_admin()
        ) WITH CHECK (
            user_id = app_current_user_id() OR app_is_platform_admin()
        )
        """
    )

    for table in ("login_history", "security_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY {table}_insert ON {table} FOR INSERT WITH CHECK (true)")
        op.execute(
            f"""
            CREATE POLICY {table}_select ON {table} FOR SELECT USING (
                app_is_platform_admin()
                OR tenant_id = app_current_tenant_id()
                OR user_id = app_current_user_id()
            )
            """
        )

    op.execute("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY audit_logs_insert ON audit_logs FOR INSERT WITH CHECK (true)")
    op.execute(
        """
        CREATE POLICY audit_logs_select ON audit_logs FOR SELECT USING (
            app_is_platform_admin() OR tenant_id = app_current_tenant_id()
        )
        """
    )

    # ---------- Privileges for the runtime role ----------
    op.execute(f"REVOKE INSERT, UPDATE, DELETE ON roles, permissions, role_permissions FROM {APP_ROLE}")
    for table in ("login_history", "security_events", "audit_logs"):
        op.execute(f"REVOKE UPDATE, DELETE ON {table} FROM {APP_ROLE}")
    op.execute(f"REVOKE DELETE ON companies, users, memberships, company_settings, refresh_tokens FROM {APP_ROLE}")


def downgrade() -> None:
    for table in (
        "audit_logs",
        "security_events",
        "login_history",
        "refresh_tokens",
        "company_settings",
        "memberships",
        "role_permissions",
        "permissions",
        "roles",
        "users",
        "companies",
    ):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    for fn in (
        "app_login_email()",
        "app_is_platform_admin()",
        "app_current_user_id()",
        "app_current_tenant_id()",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {fn}")
