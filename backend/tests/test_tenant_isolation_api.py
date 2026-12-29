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


async def test_driver_api_is_tenant_scoped(client, platform_admin):
    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    created = await client.post(
        "/api/v1/drivers",
        json={"full_name": "Tenant A Driver"},
        headers=headers_a,
    )
    assert created.status_code == 201, created.text
    driver_id = created.json()["id"]

    listed = await client.get("/api/v1/drivers", headers=headers_b)
    assert listed.status_code == 200
    assert listed.json()["total"] == 0
    assert listed.json()["items"] == []

    assert (await client.get(f"/api/v1/drivers/{driver_id}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/drivers/{driver_id}",
            json={"full_name": "Renamed by B"},
            headers=headers_b,
        )
    ).status_code == 404
    assert (await client.delete(f"/api/v1/drivers/{driver_id}", headers=headers_b)).status_code == 404

    assert (await client.get(f"/api/v1/drivers/{driver_id}", headers=headers_a)).status_code == 200


async def test_company_settings_api_is_tenant_scoped(client, platform_admin):
    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    updated = await client.patch(
        "/api/v1/company/settings",
        json={"timezone": "UTC"},
        headers=headers_a,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["timezone"] == "UTC"

    settings_b = await client.get("/api/v1/company/settings", headers=headers_b)
    assert settings_b.status_code == 200
    assert settings_b.json()["timezone"] == "Asia/Kolkata"


async def test_alert_notification_api_is_tenant_scoped(client, platform_admin):
    import uuid

    import psycopg

    from tests.db_utils import owner_dsn
    from tests.helpers import create_vehicle

    company_a, company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    vehicle_a = await create_vehicle(
        client, session_a["access_token"], registration_number="KA01AL0099"
    )
    alert_id = uuid.uuid4()
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO alerts (id, tenant_id, vehicle_id, alert_type, severity, status, occurred_at, message) "
            "VALUES (%s, %s, %s, 'overspeed', 'medium', 'open', now(), 'Speeding')",
            (alert_id, uuid.UUID(company_a["id"]), uuid.UUID(vehicle_a["id"])),
        )

    assert (await client.get(f"/api/v1/alerts/{alert_id}", headers=headers_b)).status_code == 404
    assert (
        await client.get(f"/api/v1/alerts/{alert_id}/notifications", headers=headers_b)
    ).status_code == 404

    own = await client.get(f"/api/v1/alerts/{alert_id}", headers=headers_a)
    assert own.status_code == 200
    notifications = await client.get(
        f"/api/v1/alerts/{alert_id}/notifications", headers=headers_a
    )
    assert notifications.status_code == 200


async def test_geofence_events_api_is_tenant_scoped(client, platform_admin):
    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    created = await client.post(
        "/api/v1/geofences",
        json={
            "name": "Tenant A Event Zone",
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

    listed = await client.get("/api/v1/geofences/events", headers=headers_b)
    assert listed.status_code == 200
    assert listed.json()["total"] == 0
    assert listed.json()["items"] == []

    filtered = await client.get(
        "/api/v1/geofences/events", params={"geofence_id": geofence_id}, headers=headers_b
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 0
    assert filtered.json()["items"] == []


async def test_tracking_trips_api_is_tenant_scoped(client, platform_admin):
    from tests.helpers import create_vehicle

    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_b = bearer(session_b["access_token"])

    vehicle_a = await create_vehicle(
        client, session_a["access_token"], registration_number="KA01TR0001"
    )

    cross = await client.get(
        "/api/v1/tracking/trips",
        params={"vehicle_id": vehicle_a["id"]},
        headers=headers_b,
    )
    assert cross.status_code == 404


async def test_report_read_endpoints_are_tenant_scoped(client, platform_admin):
    from datetime import date

    from tests.helpers import create_vehicle, register_device

    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    vehicle_a = await create_vehicle(
        client, session_a["access_token"], registration_number="KA01RP0001"
    )
    device_a = await register_device(
        client, session_a["access_token"], imei="722222222222222"
    )
    geofence = await client.post(
        "/api/v1/geofences",
        json={
            "name": "Tenant A Report Zone",
            "shape_type": "circle",
            "center_latitude": 12.97,
            "center_longitude": 77.59,
            "radius_m": 500,
            "is_active": True,
        },
        headers=headers_a,
    )
    assert geofence.status_code == 201, geofence.text
    geofence_id = geofence.json()["id"]

    today = date.today().isoformat()
    endpoints = [
        ("/api/v1/reports/daily", {"start_date": today, "end_date": today, "vehicle_id": vehicle_a["id"]}),
        ("/api/v1/reports/trips", {"start_date": today, "end_date": today, "vehicle_id": vehicle_a["id"]}),
        ("/api/v1/reports/distance", {"start_date": today, "end_date": today, "vehicle_id": vehicle_a["id"]}),
        ("/api/v1/reports/idle", {"start_date": today, "end_date": today, "vehicle_id": vehicle_a["id"]}),
        ("/api/v1/reports/overspeed", {"start_date": today, "end_date": today, "vehicle_id": vehicle_a["id"]}),
        ("/api/v1/reports/geofence", {"start_date": today, "end_date": today, "vehicle_id": vehicle_a["id"], "geofence_id": geofence_id}),
    ]
    for path, params in endpoints:
        response = await client.get(path, params=params, headers=headers_b)
        assert response.status_code == 200, response.text
        assert response.json() == [], (path, response.text)

    device_health = await client.get(
        "/api/v1/reports/device-health",
        params={"device_id": device_a["id"]},
        headers=headers_b,
    )
    assert device_health.status_code == 200, device_health.text
    assert device_health.json() == []

    offline = await client.get("/api/v1/reports/offline-vehicles", headers=headers_b)
    assert offline.status_code == 200, offline.text
    assert offline.json() == []

    utilization = await client.get(
        "/api/v1/reports/fleet-utilization",
        params={"start_date": today, "end_date": today},
        headers=headers_b,
    )
    assert utilization.status_code == 200, utilization.text
    assert utilization.json()["total_vehicles"] == 0


async def test_report_export_retry_api_is_tenant_scoped(client, platform_admin):
    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    failed = await client.post(
        "/api/v1/reports/export",
        json={"report_type": "unknown-report", "format": "csv"},
        headers=headers_a,
    )
    assert failed.status_code == 201, failed.text
    export_id = failed.json()["id"]

    # Wait for the background job to fail.
    import asyncio

    for _ in range(50):
        status_response = await client.get(
            f"/api/v1/reports/exports/{export_id}", headers=headers_a
        )
        if status_response.json()["status"] == "failed":
            break
        await asyncio.sleep(0.1)

    assert (
        await client.post(
            f"/api/v1/reports/exports/{export_id}/retry", headers=headers_b
        )
    ).status_code == 404

    retried = await client.post(
        f"/api/v1/reports/exports/{export_id}/retry", headers=headers_a
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "failed"


async def test_auth_me_is_tenant_scoped(client, platform_admin):
    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    me_a = await client.get("/api/v1/auth/me", headers=headers_a)
    me_b = await client.get("/api/v1/auth/me", headers=headers_b)
    assert me_a.status_code == 200
    assert me_b.status_code == 200
    assert [m["company_id"] for m in me_a.json()["memberships"]] == [
        _company_a["id"]
    ]
    assert [m["company_id"] for m in me_b.json()["memberships"]] == [
        _company_b["id"]
    ]


async def test_vehicle_api_is_tenant_scoped(client, platform_admin):
    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    created = await client.post(
        "/api/v1/vehicles",
        json={"registration_number": "KA01TS0001", "category": "bus"},
        headers=headers_a,
    )
    assert created.status_code == 201, created.text
    vehicle_id = created.json()["id"]

    listed = await client.get("/api/v1/vehicles", headers=headers_b)
    assert listed.status_code == 200
    assert listed.json()["total"] == 0
    assert listed.json()["items"] == []

    assert (await client.get(f"/api/v1/vehicles/{vehicle_id}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/vehicles/{vehicle_id}",
            json={"manufacturer": "Other"},
            headers=headers_b,
        )
    ).status_code == 404
    assert (await client.delete(f"/api/v1/vehicles/{vehicle_id}", headers=headers_b)).status_code == 404

    assert (await client.get(f"/api/v1/vehicles/{vehicle_id}", headers=headers_a)).status_code == 200


async def test_device_api_is_tenant_scoped(client, platform_admin):
    from tests.helpers import register_device

    _company_a, _company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    vehicle_a = await client.post(
        "/api/v1/vehicles",
        json={"registration_number": "KA01DV0001", "category": "bus"},
        headers=headers_a,
    )
    assert vehicle_a.status_code == 201, vehicle_a.text
    vehicle_a_id = vehicle_a.json()["id"]

    device = await register_device(client, session_a["access_token"], imei="999000111222333")
    device_id = device["id"]

    listed = await client.get("/api/v1/devices", headers=headers_b)
    assert listed.status_code == 200
    assert listed.json()["total"] == 0
    assert listed.json()["items"] == []

    assert (await client.get(f"/api/v1/devices/{device_id}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/devices/{device_id}",
            json={"manufacturer": "Other"},
            headers=headers_b,
        )
    ).status_code == 404
    assert (await client.get(f"/api/v1/devices/{device_id}/assignments", headers=headers_b)).status_code == 404
    assert (await client.get(f"/api/v1/devices/{device_id}/health", headers=headers_b)).status_code == 404

    # Assign in tenant A, then tenant B cannot assign or unassign it.
    assigned = await client.post(
        f"/api/v1/devices/{device_id}/assign",
        json={"vehicle_id": vehicle_a_id},
        headers=headers_a,
    )
    assert assigned.status_code == 200, assigned.text

    vehicle_b = await client.post(
        "/api/v1/vehicles",
        json={"registration_number": "KA01DV0002", "category": "bus"},
        headers=headers_b,
    )
    assert vehicle_b.status_code == 201, vehicle_b.text

    assert (
        await client.post(
            f"/api/v1/devices/{device_id}/assign",
            json={"vehicle_id": vehicle_b.json()["id"]},
            headers=headers_b,
        )
    ).status_code == 404
    assert (await client.post(f"/api/v1/devices/{device_id}/unassign", headers=headers_b)).status_code == 404

    unassigned = await client.post(f"/api/v1/devices/{device_id}/unassign", headers=headers_a)
    assert unassigned.status_code == 204, unassigned.text


async def test_alert_api_is_tenant_scoped(client, platform_admin):
    import uuid

    import psycopg

    from tests.db_utils import owner_dsn
    from tests.helpers import create_vehicle

    company_a, company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    vehicle_a = await create_vehicle(
        client, session_a["access_token"], registration_number="KA01AL0001"
    )
    alert_id = uuid.uuid4()
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO alerts (id, tenant_id, vehicle_id, alert_type, severity, status, occurred_at, message) "
            "VALUES (%s, %s, %s, 'overspeed', 'medium', 'open', now(), 'Speeding')",
            (alert_id, uuid.UUID(company_a["id"]), uuid.UUID(vehicle_a["id"])),
        )

    listed = await client.get("/api/v1/alerts", headers=headers_b)
    assert listed.status_code == 200
    assert listed.json()["total"] == 0
    assert listed.json()["items"] == []

    assert (await client.get(f"/api/v1/alerts/{alert_id}", headers=headers_b)).status_code == 404
    assert (await client.get(f"/api/v1/alerts/{alert_id}/notifications", headers=headers_b)).status_code == 404
    assert (await client.post(f"/api/v1/alerts/{alert_id}/acknowledge", headers=headers_b)).status_code == 404
    assert (await client.post(f"/api/v1/alerts/{alert_id}/resolve", headers=headers_b)).status_code == 404

    assert (await client.get(f"/api/v1/alerts/{alert_id}", headers=headers_a)).status_code == 200


async def test_user_api_is_tenant_scoped(client, platform_admin):
    company_a, company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    invited = await client.post(
        "/api/v1/users/invite",
        json={"email": "tenant-user-a@co.in", "full_name": "Tenant User A", "role": "viewer", "password": "StrongPass123!"},
        headers=headers_a,
    )
    assert invited.status_code == 201, invited.text
    user_id = invited.json()["user_id"]

    assert (await client.patch(f"/api/v1/users/{user_id}", json={"full_name": "Renamed"}, headers=headers_b)).status_code == 404
    assert (await client.delete(f"/api/v1/users/{user_id}", headers=headers_b)).status_code == 404

    removed = await client.delete(f"/api/v1/users/{user_id}", headers=headers_a)
    assert removed.status_code == 204, removed.text


async def test_trip_and_tracking_api_is_tenant_scoped(client, platform_admin):
    import uuid

    import psycopg

    from datetime import datetime, timezone
    from tests.db_utils import owner_dsn
    from tests.helpers import create_vehicle, register_device

    company_a, company_b, session_a, session_b = await _two_companies(
        client, platform_admin
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    vehicle_a = await create_vehicle(
        client, session_a["access_token"], registration_number="KA01TR0001"
    )
    device_a = await register_device(client, session_a["access_token"], imei="888000111222333")

    trip_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO trips (id, tenant_id, vehicle_id, device_id, status, start_time, distance_km) "
            "VALUES (%s, %s, %s, %s, 'completed', %s, 1.5)",
            (trip_id, uuid.UUID(company_a["id"]), uuid.UUID(vehicle_a["id"]), uuid.UUID(device_a["id"]), now),
        )

    listed = await client.get("/api/v1/trips", headers=headers_b)
    assert listed.status_code == 200
    assert listed.json()["items"] == []

    assert (await client.get(f"/api/v1/trips/{trip_id}", headers=headers_b)).status_code == 404
    tracking_trips = await client.get("/api/v1/tracking/trips", params={"vehicle_id": vehicle_a["id"]}, headers=headers_b)
    assert tracking_trips.status_code == 404

    current = await client.get("/api/v1/tracking/current", headers=headers_b)
    assert current.status_code == 200
    assert current.json() == []

    positions = await client.get(
        "/api/v1/tracking/positions",
        params={"vehicle_id": vehicle_a["id"], "from": now.isoformat(), "to": now.isoformat()},
        headers=headers_b,
    )
    assert positions.status_code == 404
