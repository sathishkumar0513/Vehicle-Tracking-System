"""API-level tenant isolation tests for newer fleet features."""

from __future__ import annotations

from tests.helpers import bearer, create_company_with_admin, login_ok


async def _two_companies(client, platform_admin):
    company_a = await create_company_with_admin(
        client,
        platform_admin["access_token"],
        name="Tenant Iso A",
        admin_email="tenant-iso-a@co.in",
    )
    company_b = await create_company_with_admin(
        client,
        platform_admin["access_token"],
        name="Tenant Iso B",
        admin_email="tenant-iso-b@co.in",
    )
    session_a = await login_ok(client, "tenant-iso-a@co.in")
    session_b = await login_ok(client, "tenant-iso-b@co.in")
    return company_a, company_b, session_a, session_b


async def test_geofence_api_is_tenant_scoped(client, platform_admin):
    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    created = await client.post(
        "/api/v1/geofences",
        json={
            "name": "Tenant A Zone",
            "shape_type": "circle",
            "center_latitude": 12.97,
            "center_longitude": 77.59,
            "radius_m": 500,
            "is_active": True,
        },
        headers=headers_a,
    )
    assert created.status_code == 201, created.text
    geofence_id = created.json()["id"]

    listed = await client.get("/api/v1/geofences", headers=headers_b)
    assert listed.status_code == 200
    assert listed.json()["total"] == 0
    assert listed.json()["items"] == []

    assert (await client.get(f"/api/v1/geofences/{geofence_id}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/geofences/{geofence_id}",
            json={"name": "Renamed by B"},
            headers=headers_b,
        )
    ).status_code == 404
    assert (await client.delete(f"/api/v1/geofences/{geofence_id}", headers=headers_b)).status_code == 404

    assert (await client.get(f"/api/v1/geofences/{geofence_id}", headers=headers_a)).status_code == 200


async def test_alert_rule_api_is_tenant_scoped(client, platform_admin):
    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    created = await client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "Tenant A Rule",
            "alert_type": "overspeed",
            "severity": "medium",
            "cooldown_seconds": 0,
            "threshold": {"speed_kmh": 80},
        },
        headers=headers_a,
    )
    assert created.status_code == 201, created.text
    rule_id = created.json()["id"]

    listed = await client.get("/api/v1/alerts/rules", headers=headers_b)
    assert listed.status_code == 200
    assert listed.json()["total"] == 0
    assert listed.json()["items"] == []

    assert (await client.get(f"/api/v1/alerts/rules/{rule_id}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/alerts/rules/{rule_id}",
            json={"name": "Renamed by B"},
            headers=headers_b,
        )
    ).status_code == 404
    assert (await client.delete(f"/api/v1/alerts/rules/{rule_id}", headers=headers_b)).status_code == 404

    assert (await client.get(f"/api/v1/alerts/rules/{rule_id}", headers=headers_a)).status_code == 200


async def test_report_export_api_is_tenant_scoped(client, platform_admin):
    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    export_a = await client.post(
        "/api/v1/reports/export",
        json={
            "report_type": "geofence",
            "format": "json",
            "start_date": "2026-12-22",
            "end_date": "2026-12-29",
        },
        headers=headers_a,
    )
    assert export_a.status_code == 201, export_a.text
    export_a_id = export_a.json()["id"]

    export_b = await client.post(
        "/api/v1/reports/export",
        json={
            "report_type": "geofence",
            "format": "csv",
            "start_date": "2026-12-22",
            "end_date": "2026-12-29",
        },
        headers=headers_b,
    )
    assert export_b.status_code == 201, export_b.text
    export_b_id = export_b.json()["id"]

    list_a = await client.get("/api/v1/reports/exports", headers=headers_a)
    assert list_a.status_code == 200
    assert [item["id"] for item in list_a.json()] == [export_a_id]

    list_b = await client.get("/api/v1/reports/exports", headers=headers_b)
    assert list_b.status_code == 200
    assert [item["id"] for item in list_b.json()] == [export_b_id]

    assert (await client.get(f"/api/v1/reports/exports/{export_a_id}", headers=headers_b)).status_code == 404
    assert (await client.get(f"/api/v1/reports/exports/{export_a_id}/download", headers=headers_b)).status_code == 404
    assert (await client.get(f"/api/v1/reports/exports/{export_b_id}", headers=headers_a)).status_code == 404
    assert (await client.get(f"/api/v1/reports/exports/{export_b_id}/download", headers=headers_a)).status_code == 404


async def test_report_schedule_api_is_tenant_scoped(client, platform_admin):
    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    created = await client.post(
        "/api/v1/reports/schedules",
        json={
            "name": "Tenant A Schedule",
            "report_type": "daily",
            "format": "csv",
            "frequency": "daily",
            "timezone": "UTC",
            "is_active": True,
            "next_run_at": "2026-12-30T00:00:00Z",
        },
        headers=headers_a,
    )
    assert created.status_code == 201, created.text
    schedule_id = created.json()["id"]

    listed = await client.get("/api/v1/reports/schedules", headers=headers_b)
    assert listed.status_code == 200
    assert listed.json() == []

    assert (
        await client.patch(
            f"/api/v1/reports/schedules/{schedule_id}",
            json={"name": "Renamed by B"},
            headers=headers_b,
        )
    ).status_code == 404
    assert (await client.delete(f"/api/v1/reports/schedules/{schedule_id}", headers=headers_b)).status_code == 404

    assert (await client.get("/api/v1/reports/schedules", headers=headers_a)).status_code == 200
    assert [item["id"] for item in (await client.get("/api/v1/reports/schedules", headers=headers_a)).json()] == [schedule_id]
