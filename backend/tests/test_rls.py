"""Direct database tests for Row-Level Security and the seeded catalog."""

from __future__ import annotations

import uuid

import psycopg
import pytest

from app.permissions.catalog import (
    PERMISSION_DEFINITIONS,
    ROLE_PERMISSION_CODES,
)
from tests.db_utils import app_connection, app_dsn, fetch_all, fetch_one, owner_dsn
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok, register_device


async def _two_companies(client, platform_admin):
    company_a = await create_company_with_admin(
        client, platform_admin["access_token"], name="RLS Alpha", admin_email="rlsa@co.in"
    )
    company_b = await create_company_with_admin(
        client, platform_admin["access_token"], name="RLS Beta", admin_email="rlsb@co.in"
    )
    session_a = await login_ok(client, "rlsa@co.in")
    session_b = await login_ok(client, "rlsb@co.in")
    return company_a, company_b, session_a, session_b


async def test_runtime_role_is_restricted_and_tables_have_rls(client, platform_admin):
    with psycopg.connect(app_dsn()) as conn:
        row = conn.execute(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
        ).fetchone()
        assert row == (False, False)
        current_role = conn.execute("SELECT current_user").fetchone()[0]
        assert current_role == "sajo_vts_app"

    tables = [
        "companies",
        "users",
        "memberships",
        "company_settings",
        "refresh_tokens",
        "login_history",
        "security_events",
        "audit_logs",
        "vehicles",
        "cctv_cameras",
        "cctv_recordings",
        "gps_devices",
        "device_assignments",
        "device_health",
        "positions",
        "current_positions",
        "trips",
        "trip_points",
        "trip_events",
        "alert_rules",
        "alert_rule_geofences",
        "alerts",
        "notifications",
        "notification_delivery_logs",
    ]
    rows = fetch_all(
        "SELECT tablename, tableowner FROM pg_tables WHERE schemaname = 'public' AND tablename = ANY(%s)",
        (tables,),
    )
    owners = dict(rows)
    assert set(owners) == set(tables)
    assert all(owner == "sajo_vts_owner" for owner in owners.values())

    rls = fetch_all(
        "SELECT relname, relrowsecurity FROM pg_class WHERE relname = ANY(%s)",
        (tables,),
    )
    assert dict(rls) == {name: True for name in tables}


async def test_seeded_roles_and_permissions_match_catalog(client):
    permission_rows = fetch_all("SELECT code FROM permissions")
    assert {row[0] for row in permission_rows} == {item[0] for item in PERMISSION_DEFINITIONS}

    mapping_rows = fetch_all(
        "SELECT r.code, p.code FROM role_permissions rp "
        "JOIN roles r ON r.id = rp.role_id JOIN permissions p ON p.id = rp.permission_id"
    )
    expected = {
        (role_code, perm_code)
        for role_code, perm_codes in ROLE_PERMISSION_CODES.items()
        for perm_code in perm_codes
    }
    assert set(mapping_rows) == expected

    role_codes = {row[0] for row in fetch_all("SELECT code FROM roles")}
    assert role_codes == set(ROLE_PERMISSION_CODES)


async def test_no_context_sees_nothing(client, platform_admin):
    await _two_companies(client, platform_admin)

    with app_connection() as conn:
        for table in ("companies", "memberships", "company_settings", "refresh_tokens", "users"):
            count = conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            assert count == 0, f"{table} leaked rows without context"


async def test_tenant_context_is_isolated_across_tables(client, platform_admin):
    company_a, company_b, session_a, session_b = await _two_companies(client, platform_admin)
    a_id, b_id = uuid.UUID(company_a["id"]), uuid.UUID(company_b["id"])
    user_a_id, user_b_id = uuid.UUID(session_a["user"]["id"]), uuid.UUID(session_b["user"]["id"])

    # Tenant A context sees only A's company, memberships and settings.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        companies = [row[0] for row in conn.execute("SELECT id FROM companies").fetchall()]
        assert companies == [a_id]

        memberships = [row[0] for row in conn.execute("SELECT tenant_id FROM memberships").fetchall()]
        assert memberships == [a_id]

        settings = [row[0] for row in conn.execute("SELECT tenant_id FROM company_settings").fetchall()]
        assert settings == [a_id]

        users = {row[0] for row in conn.execute("SELECT id FROM users").fetchall()}
        assert users == {user_a_id}

        tokens = {row[0] for row in conn.execute("SELECT user_id FROM refresh_tokens").fetchall()}
        assert tokens == {user_a_id}

        # Cross-tenant UPDATE affects zero rows.
        updated = conn.execute(
            "UPDATE companies SET name = 'Hacked' WHERE id = %s", (b_id,)
        )
        assert updated.rowcount == 0

        updated_settings = conn.execute(
            "UPDATE company_settings SET offline_threshold_minutes = 99 WHERE tenant_id = %s", (b_id,)
        )
        assert updated_settings.rowcount == 0

        updated_membership = conn.execute(
            "UPDATE memberships SET status = 'suspended' WHERE tenant_id = %s", (b_id,)
        )
        assert updated_membership.rowcount == 0

    # The other tenant's data is unchanged.
    assert fetch_one("SELECT name FROM companies WHERE id = %s", (b_id,)) == ("RLS Beta",)
    assert fetch_one(
        "SELECT offline_threshold_minutes FROM company_settings WHERE tenant_id = %s", (b_id,)
    ) == (15,)

    # User context alone (no tenant) sees own refresh tokens and own memberships only.
    with app_connection(user_id=user_b_id) as conn:
        tokens = {row[0] for row in conn.execute("SELECT user_id FROM refresh_tokens").fetchall()}
        assert tokens == {user_b_id}
        membership_users = {row[0] for row in conn.execute("SELECT user_id FROM memberships").fetchall()}
        assert membership_users == {user_b_id}
        visible_companies = {row[0] for row in conn.execute("SELECT id FROM companies").fetchall()}
        assert visible_companies == {b_id}


async def test_tenant_context_cannot_insert_into_other_tenant(client, platform_admin):
    company_a, company_b, session_a, session_b = await _two_companies(client, platform_admin)
    a_id, b_id = uuid.UUID(company_a["id"]), uuid.UUID(company_b["id"])
    user_a_id, user_b_id = uuid.UUID(session_a["user"]["id"]), uuid.UUID(session_b["user"]["id"])

    # Company insert requires platform admin.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("INSERT INTO companies (name, code) VALUES ('Rogue', 'rogue')")

    # Membership insert into another tenant is blocked by WITH CHECK.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO memberships (tenant_id, user_id, role_id) "
                "VALUES (%s, %s, (SELECT id FROM roles WHERE code = 'viewer'))",
                (b_id, user_b_id),
            )

    # Settings insert for another tenant is blocked.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO company_settings (tenant_id, timezone) VALUES (%s, 'UTC')", (b_id,)
            )

    # Refresh token insert for another user is blocked.
    with app_connection(user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO refresh_tokens (user_id, token_hash, family_id, expires_at) "
                "VALUES (%s, %s, gen_random_uuid(), now() + interval '1 day')",
                (user_b_id, "a" * 64),
            )

    # Login email context exposes only that email's user row.
    with app_connection(login_email="rlsb@co.in") as conn:
        emails = [row[0] for row in conn.execute("SELECT email FROM users").fetchall()]
        assert emails == ["rlsb@co.in"]

    # Nothing was written.
    assert fetch_one("SELECT count(*) FROM memberships WHERE tenant_id = %s", (b_id,)) == (1,)
    assert fetch_one("SELECT count(*) FROM company_settings WHERE tenant_id = %s", (b_id,)) == (1,)


async def test_audit_tables_are_append_only_for_runtime_role(client, platform_admin):
    company_a, _company_b, session_a, _session_b = await _two_companies(client, platform_admin)
    a_id = uuid.UUID(company_a["id"])
    user_a_id = uuid.UUID(session_a["user"]["id"])

    assert fetch_one("SELECT count(*) FROM audit_logs WHERE tenant_id = %s", (a_id,)) == (1,)

    for table in ("audit_logs", "login_history", "security_events"):
        with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(f"DELETE FROM {table}")

    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE audit_logs SET action = 'tampered'")

    # Append-only inserts still work in tenant context.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        conn.execute(
            "INSERT INTO audit_logs (tenant_id, actor_user_id, action, resource_type) "
            "VALUES (%s, %s, 'test.append', 'test')",
            (a_id, user_a_id),
        )
        conn.commit()

    assert fetch_one("SELECT count(*) FROM audit_logs WHERE action = 'test.append'") == (1,)


async def test_catalog_tables_are_read_only_for_runtime_role(client):
    statements = (
        "INSERT INTO roles (code, name) VALUES ('hacker', 'Hacker')",
        "UPDATE permissions SET description = 'x'",
        "DELETE FROM role_permissions",
    )
    for statement in statements:
        # Each statement gets a fresh transaction so the first error does not abort the next check.
        with app_connection() as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(statement)


async def test_api_cross_tenant_access_is_denied(client, platform_admin):
    company_a, company_b, session_a, session_b = await _two_companies(client, platform_admin)
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    # Company B admin cannot read or patch Company A.
    assert (await client.get(f"/api/v1/companies/{company_a['id']}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/companies/{company_a['id']}", json={"name": "Nope"}, headers=headers_b
        )
    ).status_code == 404

    # Sequential requests with different tenants stay isolated (no context leak via pool).
    for _ in range(3):
        list_a = await client.get("/api/v1/companies", headers=headers_a)
        list_b = await client.get("/api/v1/companies", headers=headers_b)
        assert [row["id"] for row in list_a.json()] == [company_a["id"]]
        assert [row["id"] for row in list_b.json()] == [company_b["id"]]

    # Users list is tenant scoped.
    users_a = await client.get("/api/v1/users", headers=headers_a)
    users_b = await client.get("/api/v1/users", headers=headers_b)
    assert [row["email"] for row in users_a.json()] == ["rlsa@co.in"]
    assert [row["email"] for row in users_b.json()] == ["rlsb@co.in"]


async def test_fleet_tables_use_strict_tenant_rls(client, platform_admin):
    company_a, company_b, session_a, session_b = await _two_companies(client, platform_admin)
    a_id, b_id = uuid.UUID(company_a["id"]), uuid.UUID(company_b["id"])
    user_a_id = uuid.UUID(session_a["user"]["id"])

    vehicle_a = await create_vehicle(client, session_a["access_token"], registration_number="KA01RL0001")
    vehicle_b = await create_vehicle(client, session_b["access_token"], registration_number="KA01RL0002")
    device_a = await register_device(client, session_a["access_token"], imei="611111111111111")
    device_b = await register_device(client, session_b["access_token"], imei="622222222222222")

    # No context: nothing visible in fleet tenant tables.
    with app_connection() as conn:
        for table in ("vehicles", "gps_devices", "device_assignments", "device_health"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table
        # The category catalog is global and readable.
        assert conn.execute("SELECT count(*) FROM vehicle_categories").fetchone()[0] == 4

    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        vehicles = [row[0] for row in conn.execute("SELECT id FROM vehicles").fetchall()]
        assert vehicles == [uuid.UUID(vehicle_a["id"])]
        devices = [row[0] for row in conn.execute("SELECT id FROM gps_devices").fetchall()]
        assert devices == [uuid.UUID(device_a["id"])]

        # Cross-tenant updates affect zero rows.
        updated_vehicle = conn.execute(
            "UPDATE vehicles SET status = 'inactive' WHERE id = %s", (uuid.UUID(vehicle_b["id"]),)
        )
        assert updated_vehicle.rowcount == 0
        updated_device = conn.execute(
            "UPDATE gps_devices SET status = 'faulty' WHERE id = %s", (uuid.UUID(device_b["id"]),)
        )
        assert updated_device.rowcount == 0

    # Tenant A cannot create rows for tenant B.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO vehicles (tenant_id, registration_number, category_id) "
                "VALUES (%s, 'KA01EVIL1', (SELECT id FROM vehicle_categories WHERE code = 'car'))",
                (b_id,),
            )

    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO gps_devices (tenant_id, imei, protocol) VALUES (%s, '699999999999999', 'gt06')",
                (b_id,),
            )

    # Assignment rows for another tenant are blocked by WITH CHECK.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO device_assignments (tenant_id, device_id, vehicle_id) VALUES (%s, %s, %s)",
                (b_id, uuid.UUID(device_b["id"]), uuid.UUID(vehicle_b["id"])),
            )

    # Composite tenant FKs block mixing tenant A's tenant_id with tenant B's device.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO device_assignments (tenant_id, device_id, vehicle_id) VALUES (%s, %s, %s)",
                (a_id, uuid.UUID(device_b["id"]), uuid.UUID(vehicle_a["id"])),
            )

    # and mixing tenant A's tenant_id with tenant B's vehicle.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO device_assignments (tenant_id, device_id, vehicle_id) VALUES (%s, %s, %s)",
                (a_id, uuid.UUID(device_a["id"]), uuid.UUID(vehicle_b["id"])),
            )

    # Health rows for another tenant's device are blocked by RLS / composite FK.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO device_health (tenant_id, device_id, online) VALUES (%s, %s, true)",
                (b_id, uuid.UUID(device_b["id"])),
            )

    # Category catalog is read-only for the runtime role.
    with app_connection() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("INSERT INTO vehicle_categories (code, name) VALUES ('ship', 'Ship')")

    # Nothing was modified by the blocked attempts.
    assert fetch_one("SELECT status FROM vehicles WHERE id = %s", (uuid.UUID(vehicle_b["id"]),)) == ("active",)
    assert fetch_one("SELECT status FROM gps_devices WHERE id = %s", (uuid.UUID(device_b["id"]),)) == ("active",)
    assert fetch_one("SELECT count(*) FROM device_assignments") == (0,)


async def test_fleet_tracking_and_report_rls_isolation(client, platform_admin):
    company_a, company_b, session_a, session_b = await _two_companies(client, platform_admin)
    a_id, b_id = uuid.UUID(company_a["id"]), uuid.UUID(company_b["id"])
    user_a_id = uuid.UUID(session_a["user"]["id"])

    vehicle_a_id, vehicle_b_id = uuid.uuid4(), uuid.uuid4()
    device_a_id, device_b_id = uuid.uuid4(), uuid.uuid4()
    trip_a_id, trip_b_id = uuid.uuid4(), uuid.uuid4()
    alert_a_id, alert_b_id = uuid.uuid4(), uuid.uuid4()
    export_a_id, export_b_id = uuid.uuid4(), uuid.uuid4()

    category_id = fetch_one("SELECT id FROM vehicle_categories LIMIT 1")[0]

    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        for tenant_id, vehicle_id, device_id in (
            (a_id, vehicle_a_id, device_a_id),
            (b_id, vehicle_b_id, device_b_id),
        ):
            conn.execute(
                "INSERT INTO vehicles (id, tenant_id, registration_number, category_id, status) "
                "VALUES (%s, %s, %s, %s, 'active')",
                (vehicle_id, tenant_id, f"V{str(tenant_id)[:8]}", category_id),
            )
            conn.execute(
                "INSERT INTO gps_devices (id, tenant_id, imei, protocol, status) "
                "VALUES (%s, %s, %s, 'gt06', 'active')",
                (device_id, tenant_id, "123456789012345" if tenant_id == a_id else "123456789012346"),
            )
            conn.execute(
                "INSERT INTO device_assignments (id, tenant_id, device_id, vehicle_id, assigned_at, assigned_by) "
                "VALUES (%s, %s, %s, %s, now(), %s)",
                (uuid.uuid4(), tenant_id, device_id, vehicle_id, user_a_id),
            )
            conn.execute(
                "INSERT INTO trips (id, tenant_id, vehicle_id, device_id, status, start_time, distance_km) "
                "VALUES (%s, %s, %s, %s, 'completed', now(), 1.0)",
                (trip_a_id if tenant_id == a_id else trip_b_id, tenant_id, vehicle_id, device_id),
            )
            conn.execute(
                "INSERT INTO positions (id, tenant_id, device_id, vehicle_id, traccar_position_id, fix_time, latitude, longitude) "
                "VALUES (%s, %s, %s, %s, %s, now(), 1.0, 1.0)",
                (uuid.uuid4(), tenant_id, device_id, vehicle_id, int(uuid.uuid4().int % 1000000000)),
            )
            conn.execute(
                "INSERT INTO alerts (id, tenant_id, vehicle_id, alert_type, severity, status, occurred_at, message) "
                "VALUES (%s, %s, %s, 'overspeed', 'high', 'open', now(), 'test')",
                (alert_a_id if tenant_id == a_id else alert_b_id, tenant_id, vehicle_id),
            )
            conn.execute(
                "INSERT INTO report_exports (id, tenant_id, report_type, format, status) "
                "VALUES (%s, %s, 'daily', 'csv', 'completed')",
                (export_a_id if tenant_id == a_id else export_b_id, tenant_id),
            )

    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        assert [r[0] for r in conn.execute("SELECT id FROM vehicles").fetchall()] == [vehicle_a_id]
        assert [r[0] for r in conn.execute("SELECT id FROM gps_devices").fetchall()] == [device_a_id]
        assert [r[0] for r in conn.execute("SELECT id FROM trips").fetchall()] == [trip_a_id]
        assert [r[0] for r in conn.execute("SELECT id FROM alerts").fetchall()] == [alert_a_id]
        assert [r[0] for r in conn.execute("SELECT id FROM report_exports").fetchall()] == [export_a_id]
        positions = [r[0] for r in conn.execute("SELECT vehicle_id FROM positions").fetchall()]
        assert positions == [vehicle_a_id]
        # Cross-tenant writes affect zero rows.
        assert conn.execute("UPDATE vehicles SET status='x' WHERE id = %s", (vehicle_b_id,)).rowcount == 0
        assert conn.execute("DELETE FROM alerts WHERE id = %s", (alert_b_id,)).rowcount == 0

    # Tenant B's data is unchanged.
    assert fetch_one("SELECT status FROM vehicles WHERE id = %s", (vehicle_b_id,)) == ("active",)
    assert fetch_one("SELECT count(*) FROM alerts WHERE id = %s", (alert_b_id,)) == (1,)
