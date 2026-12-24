"""Vehicle CRUD, validation, permissions and tenant isolation tests."""

from __future__ import annotations

from tests.db_utils import fetch_all, fetch_one
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok


async def _company_admin(client, platform_admin, name="Fleet Co", email="admin@fleet.in"):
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


async def test_vehicle_create_validation_and_audit(client, platform_admin):
    _, session = await _company_admin(client, platform_admin)
    headers = bearer(session["access_token"])

    categories = await client.get("/api/v1/vehicle-categories", headers=headers)
    assert categories.status_code == 200
    assert {row["code"] for row in categories.json()} == {"bus", "car", "van", "other"}

    created = await client.post(
        "/api/v1/vehicles",
        json={
            "registration_number": "ka 01 ab 1234",
            "category": "bus",
            "manufacturer": "Tata Motors",
            "model": "Starbus",
            "year": 2022,
            "fuel_type": "Diesel",
            "chassis_number": "CH12345",
            "registration_expiry": "2030-05-01",
            "insurance_expiry": "2027-05-01",
            "fitness_expiry": "2028-05-01",
            "odometer_km": 12500.5,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    vehicle = created.json()
    assert vehicle["registration_number"] == "KA01AB1234"
    assert vehicle["category_code"] == "bus"
    assert vehicle["category_name"] == "Bus"
    assert vehicle["fuel_type"] == "diesel"
    assert vehicle["status"] == "active"
    assert float(vehicle["odometer_km"]) == 12500.5
    assert vehicle["assigned_device"] is None

    # Duplicate check is case and space insensitive.
    duplicate = await client.post(
        "/api/v1/vehicles",
        json={"registration_number": "KA-01-AB-1234", "category": "bus"},
        headers=headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "registration_exists"

    bad_category = await client.post(
        "/api/v1/vehicles",
        json={"registration_number": "KA02CD5678", "category": "truck"},
        headers=headers,
    )
    assert bad_category.status_code == 400
    assert bad_category.json()["error"]["code"] == "invalid_category"

    bad_registration = await client.post(
        "/api/v1/vehicles", json={"registration_number": "A!"}, headers=headers
    )
    assert bad_registration.status_code == 422

    bad_fuel = await client.post(
        "/api/v1/vehicles",
        json={"registration_number": "KA03EF9012", "category": "car", "fuel_type": "steam"},
        headers=headers,
    )
    assert bad_fuel.status_code == 422

    bad_year = await client.post(
        "/api/v1/vehicles",
        json={"registration_number": "KA04GH3456", "category": "car", "year": 1800},
        headers=headers,
    )
    assert bad_year.status_code == 422

    audit_actions = [
        row[0]
        for row in fetch_all(
            "SELECT action FROM audit_logs WHERE resource_type = 'vehicle' ORDER BY created_at"
        )
    ]
    assert audit_actions == ["vehicle.create"]

    # The stored vehicle is scoped to the company.
    stored = fetch_one(
        "SELECT registration_number, category_id IS NOT NULL FROM vehicles WHERE id = %s",
        (vehicle["id"],),
    )
    assert stored == ("KA01AB1234", True)


async def test_vehicle_list_search_filter_pagination_update_archive(client, platform_admin):
    _, session = await _company_admin(client, platform_admin, email="ops@fleet.in")
    headers = bearer(session["access_token"])

    bus = await create_vehicle(
        client,
        session["access_token"],
        registration_number="ka01ab1234",
        category="bus",
        manufacturer="Tata Motors",
        model="Starbus",
    )
    car = await create_vehicle(
        client,
        session["access_token"],
        registration_number="MH12XY9876",
        category="car",
        manufacturer="Maruti",
        model="Ertiga",
        status="maintenance",
    )

    listed = await client.get("/api/v1/vehicles", headers=headers)
    assert listed.status_code == 200
    body = listed.json()
    assert body["total"] == 2
    assert body["page"] == 1
    assert body["page_size"] == 25
    assert [row["registration_number"] for row in body["items"]] == ["KA01AB1234", "MH12XY9876"]

    paged = await client.get("/api/v1/vehicles?page=2&page_size=1", headers=headers)
    assert paged.status_code == 200
    assert paged.json()["total"] == 2
    assert [row["registration_number"] for row in paged.json()["items"]] == ["MH12XY9876"]

    found = await client.get("/api/v1/vehicles?search=ertiga", headers=headers)
    assert [row["registration_number"] for row in found.json()["items"]] == ["MH12XY9876"]

    by_category = await client.get("/api/v1/vehicles?category=car", headers=headers)
    assert [row["registration_number"] for row in by_category.json()["items"]] == ["MH12XY9876"]

    bad_category = await client.get("/api/v1/vehicles?category=ship", headers=headers)
    assert bad_category.status_code == 400
    assert bad_category.json()["error"]["code"] == "invalid_category"

    by_status = await client.get("/api/v1/vehicles?status=maintenance", headers=headers)
    assert [row["registration_number"] for row in by_status.json()["items"]] == ["MH12XY9876"]

    bad_status = await client.get("/api/v1/vehicles?status=flying", headers=headers)
    assert bad_status.status_code == 400
    assert bad_status.json()["error"]["code"] == "invalid_status"

    detail = await client.get(f"/api/v1/vehicles/{bus['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["model"] == "Starbus"

    missing = await client.get(
        "/api/v1/vehicles/00000000-0000-0000-0000-000000000000", headers=headers
    )
    assert missing.status_code == 404

    patched = await client.patch(
        f"/api/v1/vehicles/{bus['id']}",
        json={
            "registration_number": "ka01ab9999",
            "category": "van",
            "model": "Winger",
            "manufacturer": None,
            "status": "inactive",
            "odometer_km": 13000,
        },
        headers=headers,
    )
    assert patched.status_code == 200, patched.text
    updated = patched.json()
    assert updated["registration_number"] == "KA01AB9999"
    assert updated["category_code"] == "van"
    assert updated["model"] == "Winger"
    assert updated["manufacturer"] is None
    assert updated["status"] == "inactive"
    assert float(updated["odometer_km"]) == 13000.0

    conflict = await client.patch(
        f"/api/v1/vehicles/{car['id']}",
        json={"registration_number": "KA01AB9999"},
        headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "registration_exists"

    bad_patch_category = await client.patch(
        f"/api/v1/vehicles/{car['id']}", json={"category": "rocket"}, headers=headers
    )
    assert bad_patch_category.status_code == 400

    archived = await client.delete(f"/api/v1/vehicles/{car['id']}", headers=headers)
    assert archived.status_code == 204

    gone = await client.get(f"/api/v1/vehicles/{car['id']}", headers=headers)
    assert gone.status_code == 404

    remaining = await client.get("/api/v1/vehicles", headers=headers)
    assert [row["registration_number"] for row in remaining.json()["items"]] == ["KA01AB9999"]
    assert remaining.json()["total"] == 1

    patch_archived = await client.patch(
        f"/api/v1/vehicles/{car['id']}", json={"model": "Anything"}, headers=headers
    )
    assert patch_archived.status_code == 404

    # Registration is free again after archive (partial unique index).
    recreated = await create_vehicle(
        client, session["access_token"], registration_number="MH12XY9876", category="car"
    )
    assert recreated["id"] != car["id"]

    actions = [
        row[0]
        for row in fetch_all(
            "SELECT action FROM audit_logs WHERE resource_type = 'vehicle' ORDER BY created_at"
        )
    ]
    assert actions.count("vehicle.create") == 3
    assert "vehicle.update" in actions
    assert "vehicle.archive" in actions


async def test_vehicle_permissions_matrix(client, platform_admin):
    _, session = await _company_admin(client, platform_admin)
    admin_token = session["access_token"]
    vehicle = await create_vehicle(client, admin_token)
    vehicle_id = vehicle["id"]

    viewer = await _invite_and_login(client, admin_token, "viewer@fleet.in", "viewer")
    viewer_headers = bearer(viewer["access_token"])
    assert (await client.get("/api/v1/vehicles", headers=viewer_headers)).status_code == 200
    assert (
        await client.get("/api/v1/vehicle-categories", headers=viewer_headers)
    ).status_code == 200
    assert (
        await client.get(f"/api/v1/vehicles/{vehicle_id}", headers=viewer_headers)
    ).status_code == 200
    assert (
        await client.post(
            "/api/v1/vehicles", json={"registration_number": "KA55ZZ0001"}, headers=viewer_headers
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/vehicles/{vehicle_id}", json={"model": "Nope"}, headers=viewer_headers
        )
    ).status_code == 403
    assert (
        await client.delete(f"/api/v1/vehicles/{vehicle_id}", headers=viewer_headers)
    ).status_code == 403

    dispatcher = await _invite_and_login(client, admin_token, "dispatcher@fleet.in", "dispatcher")
    dispatcher_headers = bearer(dispatcher["access_token"])
    assert (await client.get("/api/v1/vehicles", headers=dispatcher_headers)).status_code == 200
    assert (
        await client.post(
            "/api/v1/vehicles",
            json={"registration_number": "KA55ZZ0002"},
            headers=dispatcher_headers,
        )
    ).status_code == 403

    manager = await _invite_and_login(client, admin_token, "manager@fleet.in", "fleet_manager")
    manager_headers = bearer(manager["access_token"])
    manager_vehicle = await create_vehicle(
        client, manager["access_token"], registration_number="KA55ZZ0003"
    )
    patched = await client.patch(
        f"/api/v1/vehicles/{manager_vehicle['id']}",
        json={"model": "Ace"},
        headers=manager_headers,
    )
    assert patched.status_code == 200
    archived = await client.delete(
        f"/api/v1/vehicles/{manager_vehicle['id']}", headers=manager_headers
    )
    assert archived.status_code == 204


async def test_vehicle_cross_tenant_isolation(client, platform_admin):
    _, session_a = await _company_admin(client, platform_admin, name="Fleet A", email="a@fleet.in")
    _, session_b = await _company_admin(client, platform_admin, name="Fleet B", email="b@fleet.in")
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    vehicle_a = await create_vehicle(
        client, session_a["access_token"], registration_number="KA01AA1111", category="bus"
    )

    # Same registration is allowed in another tenant.
    vehicle_b = await create_vehicle(
        client, session_b["access_token"], registration_number="KA01AA1111", category="car"
    )
    assert vehicle_b["id"] != vehicle_a["id"]

    list_a = await client.get("/api/v1/vehicles", headers=headers_a)
    list_b = await client.get("/api/v1/vehicles", headers=headers_b)
    assert [row["id"] for row in list_a.json()["items"]] == [vehicle_a["id"]]
    assert [row["id"] for row in list_b.json()["items"]] == [vehicle_b["id"]]

    assert (
        await client.get(f"/api/v1/vehicles/{vehicle_a['id']}", headers=headers_b)
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/vehicles/{vehicle_a['id']}", json={"status": "inactive"}, headers=headers_b
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/vehicles/{vehicle_a['id']}", headers=headers_b)
    ).status_code == 404

    # Unchanged by the other tenant's attempts.
    check = await client.get(f"/api/v1/vehicles/{vehicle_a['id']}", headers=headers_a)
    assert check.status_code == 200
    assert check.json()["status"] == "active"
