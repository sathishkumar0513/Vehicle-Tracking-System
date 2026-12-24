"""GPS device registration, assignment lifecycle, health and isolation tests."""

from __future__ import annotations

import uuid

import psycopg

from tests.db_utils import fetch_all, fetch_one, owner_dsn
from tests.helpers import (
    bearer,
    create_company_with_admin,
    create_vehicle,
    login_ok,
    register_device,
)


async def _company_admin(client, platform_admin, name="Device Co", email="admin@device.in"):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name=name, admin_email=email
    )
    session = await login_ok(client, email)
    return company, session


async def _invite_and_login(client, admin_token, email, role):
    password = "MemberPass123!"
    response = await client.post(
        "/api/v1/users/invite",
        json={"email": email, "role": role, "full_name": f"{role} User", "password": password},
        headers=bearer(admin_token),
    )
    assert response.status_code == 201, response.text
    return await login_ok(client, email, password)


async def test_device_registration_update_list_and_permissions(client, platform_admin):
    _, session = await _company_admin(client, platform_admin)
    admin_token = session["access_token"]
    headers = bearer(admin_token)

    empty = await client.get("/api/v1/devices", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "total": 0, "page": 1, "page_size": 25}

    created = await client.post(
        "/api/v1/devices",
        json={
            "imei": "123456 789012345",
            "protocol": "GT06",
            "manufacturer": "Concox",
            "model": "GT06N",
            "firmware_version": "1.0.0",
            "sim_number": "9876543210",
            "sim_operator": "Jio",
            "apn": "internet",
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    device = created.json()
    assert device["imei"] == "123456789012345"
    assert device["protocol"] == "gt06"
    assert device["status"] == "active"
    assert device["traccar_registered"] is False
    assert device["assigned_vehicle"] is None
    assert device["assigned_at"] is None
    device_id = device["id"]

    duplicate = await client.post(
        "/api/v1/devices",
        json={"imei": "123456789012345", "protocol": "gt06"},
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "imei_exists"

    for bad_payload in (
        {"imei": "12345", "protocol": "gt06"},
        {"imei": "12345678901234A", "protocol": "gt06"},
        {"imei": "223456789012345", "protocol": "teltonika"},
        {"protocol": "gt06"},
    ):
        invalid = await client.post("/api/v1/devices", json=bad_payload, headers=headers)
        assert invalid.status_code == 422, bad_payload

    patched = await client.patch(
        f"/api/v1/devices/{device_id}",
        json={
            "model": "GT06E",
            "firmware_version": "1.2.3",
            "protocol": "ais140",
            "status": "inactive",
            "sim_operator": "Airtel",
        },
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    updated = patched.json()
    assert updated["model"] == "GT06E"
    assert updated["firmware_version"] == "1.2.3"
    assert updated["protocol"] == "ais140"
    assert updated["status"] == "inactive"
    assert updated["sim_operator"] == "Airtel"

    bad_patch = await client.patch(
        f"/api/v1/devices/{device_id}", json={"status": "lost"}, headers=headers
    )
    assert bad_patch.status_code == 422

    await register_device(client, admin_token, imei="223456789012345", manufacturer="Teltonika")

    by_search = await client.get("/api/v1/devices?search=teltonika", headers=headers)
    assert by_search.json()["total"] == 1
    assert by_search.json()["items"][0]["imei"] == "223456789012345"

    by_status = await client.get("/api/v1/devices?status=inactive", headers=headers)
    assert [row["imei"] for row in by_status.json()["items"]] == ["123456789012345"]

    bad_status = await client.get("/api/v1/devices?status=exploded", headers=headers)
    assert bad_status.status_code == 400
    assert bad_status.json()["error"]["code"] == "invalid_status"

    missing = await client.get(
        "/api/v1/devices/00000000-0000-0000-0000-000000000000", headers=headers
    )
    assert missing.status_code == 404

    # Role matrix: fleet manager can read devices but cannot register or assign.
    manager = await _invite_and_login(client, admin_token, "manager@device.in", "fleet_manager")
    manager_headers = bearer(manager["access_token"])
    assert (await client.get("/api/v1/devices", headers=manager_headers)).status_code == 200
    assert (
        await client.get(f"/api/v1/devices/{device_id}", headers=manager_headers)
    ).status_code == 200
    assert (
        await client.post(
            "/api/v1/devices",
            json={"imei": "323456789012345", "protocol": "gt06"},
            headers=manager_headers,
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/devices/{device_id}", json={"model": "Nope"}, headers=manager_headers
        )
    ).status_code == 403

    dispatcher = await _invite_and_login(client, admin_token, "dispatcher@device.in", "dispatcher")
    assert (
        await client.get("/api/v1/devices", headers=bearer(dispatcher["access_token"]))
    ).status_code == 403

    viewer = await _invite_and_login(client, admin_token, "viewer@device.in", "viewer")
    assert (
        await client.get("/api/v1/devices", headers=bearer(viewer["access_token"]))
    ).status_code == 403

    actions = [
        row[0]
        for row in fetch_all(
            "SELECT action FROM audit_logs WHERE resource_type = 'device' ORDER BY created_at"
        )
    ]
    assert actions.count("device.create") == 2
    assert "device.update" in actions


async def test_device_assignment_lifecycle(client, platform_admin):
    _, session = await _company_admin(client, platform_admin)
    admin_token = session["access_token"]
    admin_user_id = session["user"]["id"]
    headers = bearer(admin_token)

    vehicle_1 = await create_vehicle(client, admin_token, registration_number="KA01AB1111")
    vehicle_2 = await create_vehicle(
        client, admin_token, registration_number="KA01AB2222", category="car"
    )
    device_1 = await register_device(client, admin_token, imei="111111111111111")
    device_2 = await register_device(client, admin_token, imei="222222222222222")

    assigned = await client.post(
        f"/api/v1/devices/{device_1['id']}/assign",
        json={"vehicle_id": vehicle_1["id"]},
        headers=headers,
    )
    assert assigned.status_code == 200, assigned.text
    body = assigned.json()
    assert body["assigned_vehicle"]["vehicle_id"] == vehicle_1["id"]
    assert body["assigned_vehicle"]["registration_number"] == "KA01AB1111"
    assert body["assigned_at"] is not None

    vehicle_detail = await client.get(f"/api/v1/vehicles/{vehicle_1['id']}", headers=headers)
    assert vehicle_detail.json()["assigned_device"]["device_id"] == device_1["id"]
    assert vehicle_detail.json()["assigned_device"]["imei"] == "111111111111111"

    device_detail = await client.get(f"/api/v1/devices/{device_1['id']}", headers=headers)
    assert device_detail.json()["assigned_vehicle"]["vehicle_id"] == vehicle_1["id"]

    # One device per vehicle and one vehicle per device.
    device_twice = await client.post(
        f"/api/v1/devices/{device_1['id']}/assign",
        json={"vehicle_id": vehicle_2["id"]},
        headers=headers,
    )
    assert device_twice.status_code == 409
    assert device_twice.json()["error"]["code"] == "device_already_assigned"

    vehicle_twice = await client.post(
        f"/api/v1/devices/{device_2['id']}/assign",
        json={"vehicle_id": vehicle_1["id"]},
        headers=headers,
    )
    assert vehicle_twice.status_code == 409
    assert vehicle_twice.json()["error"]["code"] == "vehicle_has_device"

    # Fleet manager lacks devices.assign.
    manager = await _invite_and_login(client, admin_token, "manager@assign.in", "fleet_manager")
    denied = await client.post(
        f"/api/v1/devices/{device_2['id']}/assign",
        json={"vehicle_id": vehicle_2["id"]},
        headers=bearer(manager["access_token"]),
    )
    assert denied.status_code == 403

    # Assigned vehicle cannot be archived.
    blocked_archive = await client.delete(
        f"/api/v1/vehicles/{vehicle_1['id']}", headers=headers
    )
    assert blocked_archive.status_code == 409
    assert blocked_archive.json()["error"]["code"] == "active_device_assignment"

    history = await client.get(f"/api/v1/devices/{device_1['id']}/assignments", headers=headers)
    assert history.status_code == 200
    assert len(history.json()) == 1
    assert history.json()[0]["is_active"] is True
    assert history.json()[0]["unassigned_at"] is None
    assert history.json()[0]["vehicle_registration_number"] == "KA01AB1111"

    # Unassign closes the active assignment and keeps history.
    unassigned = await client.post(f"/api/v1/devices/{device_1['id']}/unassign", headers=headers)
    assert unassigned.status_code == 204

    again = await client.post(f"/api/v1/devices/{device_1['id']}/unassign", headers=headers)
    assert again.status_code == 404
    assert again.json()["error"]["code"] == "not_assigned"

    after = await client.get(f"/api/v1/devices/{device_1['id']}", headers=headers)
    assert after.json()["assigned_vehicle"] is None
    assert after.json()["assigned_at"] is None

    vehicle_after = await client.get(f"/api/v1/vehicles/{vehicle_1['id']}", headers=headers)
    assert vehicle_after.json()["assigned_device"] is None

    history_after = await client.get(
        f"/api/v1/devices/{device_1['id']}/assignments", headers=headers
    )
    assert len(history_after.json()) == 1
    record = history_after.json()[0]
    assert record["is_active"] is False
    assert record["unassigned_at"] is not None
    assert record["assigned_by"] == admin_user_id
    assert record["unassigned_by"] == admin_user_id

    # Device can now move to the second vehicle.
    reassigned = await client.post(
        f"/api/v1/devices/{device_1['id']}/assign",
        json={"vehicle_id": vehicle_2["id"]},
        headers=headers,
    )
    assert reassigned.status_code == 200
    history_two = await client.get(
        f"/api/v1/devices/{device_1['id']}/assignments", headers=headers
    )
    assert len(history_two.json()) == 2
    assert sum(1 for row in history_two.json() if row["is_active"]) == 1

    # First vehicle has no device now, so it can be archived.
    archived = await client.delete(f"/api/v1/vehicles/{vehicle_1['id']}", headers=headers)
    assert archived.status_code == 204

    # Archived vehicle cannot receive a device.
    archived_assign = await client.post(
        f"/api/v1/devices/{device_2['id']}/assign",
        json={"vehicle_id": vehicle_1["id"]},
        headers=headers,
    )
    assert archived_assign.status_code == 404

    # Inactive devices cannot be assigned.
    await client.patch(
        f"/api/v1/devices/{device_2['id']}", json={"status": "inactive"}, headers=headers
    )
    inactive_assign = await client.post(
        f"/api/v1/devices/{device_2['id']}/assign",
        json={"vehicle_id": vehicle_2["id"]},
        headers=headers,
    )
    assert inactive_assign.status_code == 409
    assert inactive_assign.json()["error"]["code"] == "device_not_active"

    actions = [
        row[0]
        for row in fetch_all(
            "SELECT action FROM audit_logs WHERE resource_type = 'device' ORDER BY created_at"
        )
    ]
    assert actions.count("device.assign") == 2
    assert "device.unassign" in actions


async def test_device_cross_tenant_isolation(client, platform_admin):
    _, session_a = await _company_admin(client, platform_admin, name="Devices A", email="a@device.in")
    _, session_b = await _company_admin(client, platform_admin, name="Devices B", email="b@device.in")
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    vehicle_a = await create_vehicle(client, session_a["access_token"], registration_number="KA01AA0001")
    vehicle_b = await create_vehicle(client, session_b["access_token"], registration_number="KA01BB0001")
    device_a = await register_device(client, session_a["access_token"], imei="411111111111111")
    device_b = await register_device(client, session_b["access_token"], imei="422222222222222")

    # Each tenant sees only its own device.
    list_a = await client.get("/api/v1/devices", headers=headers_a)
    list_b = await client.get("/api/v1/devices", headers=headers_b)
    assert [row["id"] for row in list_a.json()["items"]] == [device_a["id"]]
    assert [row["id"] for row in list_b.json()["items"]] == [device_b["id"]]

    # Tenant B cannot read, update, assign or inspect tenant A's device.
    assert (await client.get(f"/api/v1/devices/{device_a['id']}", headers=headers_b)).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/devices/{device_a['id']}", json={"model": "Hijack"}, headers=headers_b
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/devices/{device_a['id']}/assign",
            json={"vehicle_id": vehicle_b["id"]},
            headers=headers_b,
        )
    ).status_code == 404
    assert (
        await client.post(f"/api/v1/devices/{device_a['id']}/unassign", headers=headers_b)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/devices/{device_a['id']}/assignments", headers=headers_b)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/devices/{device_a['id']}/health", headers=headers_b)
    ).status_code == 404

    # Tenant B cannot assign its device to tenant A's vehicle.
    cross_assign = await client.post(
        f"/api/v1/devices/{device_b['id']}/assign",
        json={"vehicle_id": vehicle_a["id"]},
        headers=headers_b,
    )
    assert cross_assign.status_code == 404

    # IMEI is unique across active devices on the whole platform.
    duplicate_across = await client.post(
        "/api/v1/devices",
        json={"imei": "411111111111111", "protocol": "gt06"},
        headers=headers_b,
    )
    assert duplicate_across.status_code == 409
    assert duplicate_across.json()["error"]["code"] == "imei_exists"

    # Each tenant can still assign its own device to its own vehicle.
    own_a = await client.post(
        f"/api/v1/devices/{device_a['id']}/assign",
        json={"vehicle_id": vehicle_a["id"]},
        headers=headers_a,
    )
    own_b = await client.post(
        f"/api/v1/devices/{device_b['id']}/assign",
        json={"vehicle_id": vehicle_b["id"]},
        headers=headers_b,
    )
    assert own_a.status_code == 200
    assert own_b.status_code == 200

    # Device detail of B never mentions A's vehicle.
    detail_b = await client.get(f"/api/v1/devices/{device_b['id']}", headers=headers_b)
    assert detail_b.json()["assigned_vehicle"]["vehicle_id"] == vehicle_b["id"]


async def test_device_health_reads_are_tenant_scoped(client, platform_admin):
    company_a, session_a = await _company_admin(
        client, platform_admin, name="Health A", email="healtha@device.in"
    )
    company_b, session_b = await _company_admin(
        client, platform_admin, name="Health B", email="healthb@device.in"
    )
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    device_a = await register_device(client, session_a["access_token"], imei="511111111111111")
    device_b = await register_device(client, session_b["access_token"], imei="522222222222222")

    # No Traccar ingestion yet: API returns an empty health result.
    empty = await client.get(f"/api/v1/devices/{device_a['id']}/health", headers=headers_a)
    assert empty.status_code == 200
    assert empty.json() == {"latest": None, "recent": []}

    # Insert snapshots directly as the owner to verify the read path and RLS scope.
    device_a_id = uuid.UUID(device_a["id"])
    company_a_id = uuid.UUID(company_a["id"])
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO device_health "
            "(tenant_id, device_id, recorded_at, online, battery_voltage, external_power, gps_fix, satellites, signal_strength) "
            "VALUES (%s, %s, now() - interval '5 minutes', true, 12.10, true, true, 7, 18), "
            "(%s, %s, now(), true, 12.60, true, true, 9, 21)",
            (company_a_id, device_a_id, company_a_id, device_a_id),
        )

    health_a = await client.get(f"/api/v1/devices/{device_a['id']}/health", headers=headers_a)
    assert health_a.status_code == 200, health_a.text
    payload = health_a.json()
    assert payload["latest"]["satellites"] == 9
    assert float(payload["latest"]["battery_voltage"]) == 12.6
    assert payload["latest"]["external_power"] is True
    assert len(payload["recent"]) == 2

    # Tenant B sees nothing: A's device is hidden and B's device has no history.
    assert (
        await client.get(f"/api/v1/devices/{device_a['id']}/health", headers=headers_b)
    ).status_code == 404
    health_b = await client.get(f"/api/v1/devices/{device_b['id']}/health", headers=headers_b)
    assert health_b.status_code == 200
    assert health_b.json() == {"latest": None, "recent": []}

    stored = fetch_one("SELECT count(*) FROM device_health WHERE device_id = %s", (device_a_id,))
    assert stored == (2,)
