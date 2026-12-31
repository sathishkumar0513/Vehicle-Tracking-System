"""Driver management and driver-vehicle assignment tests."""

from __future__ import annotations

import uuid

from tests.db_utils import fetch_all, fetch_one
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok


async def _invite_and_login(client, admin_token, email, role):
    password = "MemberPass123!"
    response = await client.post(
        "/api/v1/users/invite",
        json={"email": email, "role": role, "full_name": f"{role} User", "password": password},
        headers=bearer(admin_token),
    )
    assert response.status_code == 201, response.text
    return await login_ok(client, email, password)


async def _create_driver(client, token, full_name="Ravi Kumar", **overrides):
    payload = {
        "full_name": full_name,
        "phone": "9999999999",
        "license_number": None,
        "status": "active",
    }
    payload.update(overrides)
    response = await client.post("/api/v1/drivers", json=payload, headers=bearer(token))
    assert response.status_code == 201, response.text
    return response.json()


async def test_driver_crud_and_permissions(client, platform_admin):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Driver Co", admin_email="driver@co.in"
    )
    session = await login_ok(client, "driver@co.in")
    headers = bearer(session["access_token"])

    created = await client.post(
        "/api/v1/drivers",
        json={"full_name": "Ravi Kumar", "phone": "9999999999", "license_number": "DL01", "status": "active"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    assert created.json()["vehicle_id"] is None
    assert created.json()["vehicle_registration_number"] is None
    driver_id = created.json()["id"]

    listed = await client.get("/api/v1/drivers", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    got = await client.get(f"/api/v1/drivers/{driver_id}", headers=headers)
    assert got.status_code == 200
    assert got.json()["full_name"] == "Ravi Kumar"

    updated = await client.patch(
        f"/api/v1/drivers/{driver_id}",
        json={"status": "inactive", "notes": "On leave"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "inactive"

    archived = await client.delete(f"/api/v1/drivers/{driver_id}", headers=headers)
    assert archived.status_code == 204

    missing = await client.get(f"/api/v1/drivers/{driver_id}", headers=headers)
    assert missing.status_code == 404


async def test_driver_vehicle_assignment(client, platform_admin):
    await create_company_with_admin(
        client, platform_admin["access_token"], name="Assign Co", admin_email="assign@co.in"
    )
    session = await login_ok(client, "assign@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle_one = await create_vehicle(
        client, token, registration_number="KA01DR0001", category="bus"
    )
    vehicle_two = await create_vehicle(
        client, token, registration_number="KA01DR0002", category="bus"
    )
    driver = await _create_driver(client, token)
    driver_id = driver["id"]

    # Assign, read and search by vehicle registration.
    assigned = await client.post(
        f"/api/v1/drivers/{driver_id}/assign",
        json={"vehicle_id": vehicle_one["id"]},
        headers=headers,
    )
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["vehicle_id"] == vehicle_one["id"]
    assert assigned.json()["vehicle_registration_number"] == "KA01DR0001"

    detail = await client.get(f"/api/v1/drivers/{driver_id}", headers=headers)
    assert detail.json()["vehicle_id"] == vehicle_one["id"]
    assert detail.json()["vehicle_registration_number"] == "KA01DR0001"

    by_vehicle = await client.get("/api/v1/drivers?search=KA01DR0001", headers=headers)
    assert [row["id"] for row in by_vehicle.json()["items"]] == [driver_id]
    other_vehicle = await client.get("/api/v1/drivers?search=KA01DR0002", headers=headers)
    assert other_vehicle.json()["total"] == 0

    # Assigning the same vehicle again is idempotent.
    same = await client.post(
        f"/api/v1/drivers/{driver_id}/assign",
        json={"vehicle_id": vehicle_one["id"]},
        headers=headers,
    )
    assert same.status_code == 200, same.text

    # A driver has one vehicle. Unassign before assigning another.
    conflict = await client.post(
        f"/api/v1/drivers/{driver_id}/assign",
        json={"vehicle_id": vehicle_two["id"]},
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "driver_already_assigned"
    assert conflict.json()["error"]["details"]["vehicle_id"] == vehicle_one["id"]

    # Unassign removes the link.
    unassigned = await client.post(f"/api/v1/drivers/{driver_id}/unassign", headers=headers)
    assert unassigned.status_code == 204
    detail = await client.get(f"/api/v1/drivers/{driver_id}", headers=headers)
    assert detail.json()["vehicle_id"] is None
    assert detail.json()["vehicle_registration_number"] is None

    again = await client.post(f"/api/v1/drivers/{driver_id}/unassign", headers=headers)
    assert again.status_code == 404
    assert again.json()["error"]["code"] == "not_assigned"

    # Inactive drivers, unknown drivers and unknown vehicles are refused.
    archived_vehicle = await client.delete(f"/api/v1/vehicles/{vehicle_two['id']}", headers=headers)
    assert archived_vehicle.status_code == 204
    archived_assign = await client.post(
        f"/api/v1/drivers/{driver_id}/assign",
        json={"vehicle_id": vehicle_two["id"]},
        headers=headers,
    )
    assert archived_assign.status_code == 404

    unknown = await client.post(
        f"/api/v1/drivers/{driver_id}/assign",
        json={"vehicle_id": str(uuid.uuid4())},
        headers=headers,
    )
    assert unknown.status_code == 404
    missing_driver = await client.post(
        f"/api/v1/drivers/{uuid.uuid4()}/assign",
        json={"vehicle_id": vehicle_one["id"]},
        headers=headers,
    )
    assert missing_driver.status_code == 404

    inactive_driver = await client.patch(
        f"/api/v1/drivers/{driver_id}", json={"status": "inactive"}, headers=headers
    )
    assert inactive_driver.status_code == 200
    inactive_assign = await client.post(
        f"/api/v1/drivers/{driver_id}/assign",
        json={"vehicle_id": vehicle_one["id"]},
        headers=headers,
    )
    assert inactive_assign.status_code == 409
    assert inactive_assign.json()["error"]["code"] == "driver_not_active"

    reactivated = await client.patch(
        f"/api/v1/drivers/{driver_id}", json={"status": "active"}, headers=headers
    )
    assert reactivated.status_code == 200
    final_assign = await client.post(
        f"/api/v1/drivers/{driver_id}/assign",
        json={"vehicle_id": vehicle_one["id"]},
        headers=headers,
    )
    assert final_assign.status_code == 200, final_assign.text

    actions = [
        row[0]
        for row in fetch_all(
            "SELECT action FROM audit_logs WHERE resource_type = 'driver' ORDER BY created_at"
        )
    ]
    assert actions.count("driver.assign") == 2
    assert actions.count("driver.unassign") == 1
    assert fetch_one(
        "SELECT vehicle_id FROM drivers WHERE id = %s", (uuid.UUID(driver_id),)
    ) == (uuid.UUID(vehicle_one["id"]),)


async def test_driver_vehicle_assignment_permissions_and_isolation(client, platform_admin):
    company_a = await create_company_with_admin(
        client, platform_admin["access_token"], name="Driver A", admin_email="a@driver.in"
    )
    await create_company_with_admin(
        client, platform_admin["access_token"], name="Driver B", admin_email="b@driver.in"
    )
    session_a = await login_ok(client, "a@driver.in")
    session_b = await login_ok(client, "b@driver.in")
    token_a = session_a["access_token"]
    token_b = session_b["access_token"]
    headers_a = bearer(token_a)
    headers_b = bearer(token_b)

    vehicle_a = await create_vehicle(client, token_a, registration_number="KA01DA1001")
    vehicle_b = await create_vehicle(client, token_b, registration_number="KA01DB1001")
    driver_a = await _create_driver(client, token_a, full_name="Driver A One")
    driver_b = await _create_driver(client, token_b, full_name="Driver B One")

    # Fleet manager can assign and unassign.
    manager = await _invite_and_login(client, token_a, "manager@driver.in", "fleet_manager")
    manager_headers = bearer(manager["access_token"])
    assert "drivers.assign" in manager["permissions"]
    manager_assign = await client.post(
        f"/api/v1/drivers/{driver_a['id']}/assign",
        json={"vehicle_id": vehicle_a["id"]},
        headers=manager_headers,
    )
    assert manager_assign.status_code == 200, manager_assign.text
    manager_unassign = await client.post(
        f"/api/v1/drivers/{driver_a['id']}/unassign", headers=manager_headers
    )
    assert manager_unassign.status_code == 204

    # Dispatcher can read drivers; viewer cannot read drivers. Neither can assign.
    for role, can_read in (("dispatcher", True), ("viewer", False)):
        member = await _invite_and_login(client, token_a, f"{role}@driver.in", role)
        member_headers = bearer(member["access_token"])
        assert "drivers.assign" not in member["permissions"]
        read = await client.get("/api/v1/drivers", headers=member_headers)
        assert read.status_code == (200 if can_read else 403), role
        denied = await client.post(
            f"/api/v1/drivers/{driver_a['id']}/assign",
            json={"vehicle_id": vehicle_a["id"]},
            headers=member_headers,
        )
        assert denied.status_code == 403, role
        denied_unassign = await client.post(
            f"/api/v1/drivers/{driver_a['id']}/unassign", headers=member_headers
        )
        assert denied_unassign.status_code == 403, role

    # Tenant B cannot assign tenant A's driver or use tenant A's vehicle.
    assert (
        await client.post(
            f"/api/v1/drivers/{driver_a['id']}/assign",
            json={"vehicle_id": vehicle_b["id"]},
            headers=headers_b,
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/drivers/{driver_b['id']}/assign",
            json={"vehicle_id": vehicle_a["id"]},
            headers=headers_b,
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/drivers/{driver_a['id']}/assign",
            json={"vehicle_id": vehicle_b["id"]},
            headers=headers_a,
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/drivers/{driver_a['id']}/unassign", headers=headers_b
        )
    ).status_code == 404

    # Tenant B's driver list shows only B's driver with no vehicle link.
    listed_b = await client.get("/api/v1/drivers", headers=headers_b)
    assert [row["id"] for row in listed_b.json()["items"]] == [driver_b["id"]]
    assert listed_b.json()["items"][0]["vehicle_id"] is None

    # The database composite foreign key keeps the vehicle in the same tenant.
    assert company_a["id"] == session_a["active_company_id"]
    assert fetch_one(
        "SELECT vehicle_id FROM drivers WHERE id = %s", (uuid.UUID(driver_a["id"]),)
    ) == (None,)
