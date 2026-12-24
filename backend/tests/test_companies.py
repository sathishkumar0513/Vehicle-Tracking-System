"""Company onboarding, profile, settings, status and permission tests."""

from __future__ import annotations

from tests.db_utils import fetch_all, fetch_one
from tests.helpers import bearer, create_company_with_admin, login, login_ok


async def test_only_platform_admin_can_create_company(client, platform_admin):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Acme Fleet Pvt Ltd", admin_email="admin@acme.in"
    )
    assert company["code"] == "acme-fleet-pvt-ltd"
    assert company["status"] == "active"

    settings = fetch_one("SELECT count(*) FROM company_settings WHERE tenant_id = %s", (company["id"],))
    assert settings is not None and settings[0] == 1

    audit = fetch_one(
        "SELECT action, tenant_id FROM audit_logs WHERE resource_type = 'company' AND resource_id = %s",
        (company["id"],),
    )
    assert audit is not None and audit[0] == "company.create"

    admin_session = await login_ok(client, "admin@acme.in")
    forbidden = await client.post(
        "/api/v1/companies",
        json={"name": "Rogue Co"},
        headers=bearer(admin_session["access_token"]),
    )
    assert forbidden.status_code == 403
    assert forbidden.json()["error"]["code"] == "forbidden"

    # A second company with the same name gets a unique code suffix.
    second = await create_company_with_admin(
        client, platform_admin["access_token"], name="Acme Fleet Pvt Ltd", admin_email="admin2@acme.in"
    )
    assert second["code"] == "acme-fleet-pvt-ltd-2"


async def test_duplicate_explicit_code_is_rejected(client, platform_admin):
    await create_company_with_admin(
        client, platform_admin["access_token"], name="First Co", code="shared-code", admin_email="one@co.in"
    )
    duplicate = await client.post(
        "/api/v1/companies",
        json={"name": "Second Co", "code": "shared-code"},
        headers=bearer(platform_admin["access_token"]),
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "company_code_taken"


async def test_platform_admin_lists_all_companies(client, platform_admin):
    company_a = await create_company_with_admin(
        client, platform_admin["access_token"], name="List Alpha", admin_email="la@co.in"
    )
    company_b = await create_company_with_admin(
        client, platform_admin["access_token"], name="List Beta", admin_email="lb@co.in"
    )
    response = await client.get("/api/v1/companies", headers=bearer(platform_admin["access_token"]))
    assert response.status_code == 200
    ids = {row["id"] for row in response.json()}
    assert {company_a["id"], company_b["id"]} <= ids


async def test_company_admin_reads_and_updates_only_own_company(client, platform_admin):
    company_a = await create_company_with_admin(
        client, platform_admin["access_token"], name="Own Co A", admin_email="admina@co.in"
    )
    company_b = await create_company_with_admin(
        client, platform_admin["access_token"], name="Other Co B", admin_email="adminb@co.in"
    )
    session_a = await login_ok(client, "admina@co.in")
    headers_a = bearer(session_a["access_token"])

    listed = await client.get("/api/v1/companies", headers=headers_a)
    assert listed.status_code == 200
    assert [row["id"] for row in listed.json()] == [company_a["id"]]

    own = await client.get(f"/api/v1/companies/{company_a['id']}", headers=headers_a)
    assert own.status_code == 200

    other = await client.get(f"/api/v1/companies/{company_b['id']}", headers=headers_a)
    assert other.status_code == 404

    other_patch = await client.patch(
        f"/api/v1/companies/{company_b['id']}", json={"name": "Hijacked"}, headers=headers_a
    )
    assert other_patch.status_code == 404

    updated = await client.patch(
        f"/api/v1/companies/{company_a['id']}",
        json={"name": "Own Co A Renamed", "timezone": "Asia/Kolkata"},
        headers=headers_a,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Own Co A Renamed"

    audit = fetch_all(
        "SELECT action FROM audit_logs WHERE tenant_id = %s ORDER BY created_at",
        (company_a["id"],),
    )
    assert [row[0] for row in audit] == ["company.create", "company.update"]

    # A company admin cannot use platform-only status endpoints.
    deactivate = await client.post(
        f"/api/v1/companies/{company_b['id']}/deactivate", headers=headers_a
    )
    assert deactivate.status_code == 403


async def test_company_settings_read_and_update(client, platform_admin):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Settings Co", admin_email="settings@co.in"
    )
    session = await login_ok(client, "settings@co.in")
    headers = bearer(session["access_token"])

    read = await client.get("/api/v1/company/settings", headers=headers)
    assert read.status_code == 200, read.text
    body = read.json()
    assert body["tenant_id"] == company["id"]
    assert body["currency"] == "INR"
    assert body["offline_threshold_minutes"] == 15
    assert body["overspeed_threshold_kmh"] is None

    patched = await client.patch(
        "/api/v1/company/settings",
        json={"offline_threshold_minutes": 20, "overspeed_threshold_kmh": 80},
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["offline_threshold_minutes"] == 20
    assert float(patched.json()["overspeed_threshold_kmh"]) == 80.0

    invalid = await client.patch(
        "/api/v1/company/settings", json={"currency": "rupee"}, headers=headers
    )
    assert invalid.status_code == 422

    audit = fetch_one(
        "SELECT action FROM audit_logs WHERE action = 'company_settings.update' AND tenant_id = %s",
        (company["id"],),
    )
    assert audit is not None


async def test_deactivation_blocks_access_until_reactivated(client, platform_admin):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Paused Co", admin_email="paused@co.in"
    )
    session = await login_ok(client, "paused@co.in")
    headers = bearer(session["access_token"])

    off = await client.post(
        f"/api/v1/companies/{company['id']}/deactivate",
        headers=bearer(platform_admin["access_token"]),
    )
    assert off.status_code == 200
    assert off.json()["status"] == "inactive"

    # Existing access token stops working immediately.
    me = await client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 403
    assert me.json()["error"]["code"] == "company_inactive"

    # Refresh with the old token is also rejected.
    refreshed = await client.post(
        "/api/v1/auth/refresh", json={"refresh_token": session["refresh_token"]}
    )
    assert refreshed.status_code == 403
    assert refreshed.json()["error"]["code"] == "company_inactive"

    # Login finds no active company for this user.
    blocked = await login(client, "paused@co.in")
    assert blocked.status_code == 403
    assert blocked.json()["error"]["code"] == "no_active_company"

    on = await client.post(
        f"/api/v1/companies/{company['id']}/activate",
        headers=bearer(platform_admin["access_token"]),
    )
    assert on.status_code == 200
    assert on.json()["status"] == "active"

    fresh = await login_ok(client, "paused@co.in")
    assert fresh["active_company_id"] == company["id"]

    actions = fetch_all(
        "SELECT action FROM audit_logs WHERE resource_type = 'company' AND resource_id = %s ORDER BY created_at",
        (company["id"],),
    )
    assert [row[0] for row in actions] == ["company.create", "company.inactive", "company.active"]

    missing = await client.post(
        "/api/v1/companies/00000000-0000-0000-0000-000000000000/activate",
        headers=bearer(platform_admin["access_token"]),
    )
    assert missing.status_code == 404
