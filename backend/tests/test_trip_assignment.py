"""Manual trip creation and trip driver/vehicle assignment tests."""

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
    payload = {"full_name": full_name, "status": "active"}
    payload.update(overrides)
    response = await client.post("/api/v1/drivers", json=payload, headers=bearer(token))
    assert response.status_code == 201, response.text
    return response.json()


async def _setup_company(client, platform_admin, name="Trip Co", email="trip@co.in"):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name=name, admin_email=email
    )
    session = await login_ok(client, email)
    return company, session


def _manual_trip_payload(vehicle_id: str, driver_id: str | None = None, **overrides):
    payload = {
        "vehicle_id": vehicle_id,
        "driver_id": driver_id,
        "start_time": "2026-12-30T09:00:00Z",
        "end_time": "2026-12-30T10:30:00Z",
    }
    payload.update(overrides)
    return payload


async def test_create_manual_trip_and_assign(client, platform_admin):
    _, session = await _setup_company(client, platform_admin)
    token = session["access_token"]
    headers = bearer(token)
    vehicle = await create_vehicle(client, token, registration_number="KA01TR0001", category="bus")
    vehicle_two = await create_vehicle(
        client, token, registration_number="KA01TR0002", category="bus"
    )
    driver = await _create_driver(client, token, full_name="Ravi Kumar")
    driver_two = await _create_driver(client, token, full_name="Asha Rao")

    # Create a completed manual trip with a driver.
    created = await client.post(
        "/api/v1/trips",
        json=_manual_trip_payload(vehicle["id"], driver["id"]),
        headers=headers,
    )
    assert created.status_code == 201, created.text
    trip = created.json()
    trip_id = trip["id"]
    assert trip["status"] == "completed"
    assert trip["vehicle_id"] == vehicle["id"]
    assert trip["registration_number"] == "KA01TR0001"
    assert trip["device_id"] is None
    assert trip["driver_id"] == driver["id"]
    assert trip["driver_name"] == "Ravi Kumar"
    assert trip["duration_seconds"] == 5400
    assert trip["distance_km"] == 0

    # The list, detail and events show the driver and manual source.
    listed = await client.get(f"/api/v1/trips?vehicle_id={vehicle['id']}", headers=headers)
    assert listed.status_code == 200, listed.text
    assert [row["id"] for row in listed.json()["items"]] == [trip_id]
    assert listed.json()["items"][0]["driver_name"] == "Ravi Kumar"

    detail = await client.get(f"/api/v1/trips/{trip_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    assert detail_body["driver_id"] == driver["id"]
    assert detail_body["driver_name"] == "Ravi Kumar"
    assert detail_body["points"] == []
    assert [event["event_type"] for event in detail_body["events"]] == ["start", "end"]
    assert detail_body["events"][0]["details"] == {"source": "manual"}

    # A manual trip without a driver is allowed.
    no_driver = await client.post(
        "/api/v1/trips", json=_manual_trip_payload(vehicle["id"]), headers=headers
    )
    assert no_driver.status_code == 201, no_driver.text
    assert no_driver.json()["driver_id"] is None
    assert no_driver.json()["driver_name"] is None

    # Assign a different driver and vehicle to the trip.
    assigned = await client.post(
        f"/api/v1/trips/{trip_id}/assign",
        json={"driver_id": driver_two["id"], "vehicle_id": vehicle_two["id"]},
        headers=headers,
    )
    assert assigned.status_code == 200, assigned.text
    assigned_body = assigned.json()
    assert assigned_body["driver_id"] == driver_two["id"]
    assert assigned_body["driver_name"] == "Asha Rao"
    assert assigned_body["vehicle_id"] == vehicle_two["id"]
    assert assigned_body["registration_number"] == "KA01TR0002"

    # Clearing the driver with null works. Omitted fields stay unchanged.
    cleared = await client.post(
        f"/api/v1/trips/{trip_id}/assign", json={"driver_id": None}, headers=headers
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["driver_id"] is None
    assert cleared.json()["driver_name"] is None
    assert cleared.json()["vehicle_id"] == vehicle_two["id"]

    # Empty assignment body is refused.
    empty = await client.post(f"/api/v1/trips/{trip_id}/assign", json={}, headers=headers)
    assert empty.status_code == 400
    assert empty.json()["error"]["code"] == "no_changes"
    bad_vehicle = await client.post(
        f"/api/v1/trips/{trip_id}/assign", json={"vehicle_id": None}, headers=headers
    )
    assert bad_vehicle.status_code == 422

    # Validation failures.
    bad_times = await client.post(
        "/api/v1/trips",
        json=_manual_trip_payload(
            vehicle["id"],
            start_time="2026-12-30T10:00:00Z",
            end_time="2026-12-30T09:00:00Z",
        ),
        headers=headers,
    )
    assert bad_times.status_code == 422
    unknown_vehicle = await client.post(
        "/api/v1/trips", json=_manual_trip_payload(str(uuid.uuid4())), headers=headers
    )
    assert unknown_vehicle.status_code == 404
    unknown_driver = await client.post(
        "/api/v1/trips", json=_manual_trip_payload(vehicle["id"], str(uuid.uuid4())), headers=headers
    )
    assert unknown_driver.status_code == 404

    # Inactive drivers cannot be assigned to a new or existing trip.
    inactive = await _create_driver(
        client, token, full_name="Inactive Driver", status="inactive"
    )
    inactive_create = await client.post(
        "/api/v1/trips", json=_manual_trip_payload(vehicle["id"], inactive["id"]), headers=headers
    )
    assert inactive_create.status_code == 409
    assert inactive_create.json()["error"]["code"] == "driver_not_active"
    inactive_assign = await client.post(
        f"/api/v1/trips/{trip_id}/assign", json={"driver_id": inactive["id"]}, headers=headers
    )
    assert inactive_assign.status_code == 409
    assert inactive_assign.json()["error"]["code"] == "driver_not_active"

    # Archived vehicles cannot be used for a manual trip.
    assert (
        await client.delete(f"/api/v1/vehicles/{vehicle['id']}", headers=headers)
    ).status_code == 204
    archived_vehicle = await client.post(
        "/api/v1/trips", json=_manual_trip_payload(vehicle["id"]), headers=headers
    )
    assert archived_vehicle.status_code == 404

    actions = [
        row[0]
        for row in fetch_all(
            "SELECT action FROM audit_logs WHERE resource_type = 'trip' ORDER BY created_at"
        )
    ]
    assert actions.count("trip.create_manual") == 2
    assert actions.count("trip.assign") == 2
    assert fetch_one(
        "SELECT driver_id FROM trips WHERE id = %s", (uuid.UUID(trip_id),)
    ) == (None,)


async def test_trip_assignment_permissions_and_isolation(client, platform_admin):
    company_a, session_a = await _setup_company(
        client, platform_admin, name="Trip A", email="a@trip.in"
    )
    await _setup_company(client, platform_admin, name="Trip B", email="b@trip.in")
    session_b = await login_ok(client, "b@trip.in")
    token_a = session_a["access_token"]
    token_b = session_b["access_token"]
    headers_a = bearer(token_a)
    headers_b = bearer(token_b)

    vehicle_a = await create_vehicle(client, token_a, registration_number="KA01TA1001")
    vehicle_b = await create_vehicle(client, token_b, registration_number="KA01TB1001")
    driver_a = await _create_driver(client, token_a, full_name="Driver A")
    driver_b = await _create_driver(client, token_b, full_name="Driver B")

    trip_response = await client.post(
        "/api/v1/trips", json=_manual_trip_payload(vehicle_a["id"]), headers=headers_a
    )
    assert trip_response.status_code == 201, trip_response.text
    trip_id = trip_response.json()["id"]

    # Dispatcher has trips.manage and can create and assign trips.
    dispatcher = await _invite_and_login(client, token_a, "dispatcher@trip.in", "dispatcher")
    dispatcher_headers = bearer(dispatcher["access_token"])
    assert "trips.manage" in dispatcher["permissions"]
    dispatcher_create = await client.post(
        "/api/v1/trips",
        json=_manual_trip_payload(vehicle_a["id"], driver_a["id"]),
        headers=dispatcher_headers,
    )
    assert dispatcher_create.status_code == 201, dispatcher_create.text
    dispatcher_assign = await client.post(
        f"/api/v1/trips/{trip_id}/assign",
        json={"driver_id": driver_a["id"]},
        headers=dispatcher_headers,
    )
    assert dispatcher_assign.status_code == 200, dispatcher_assign.text

    # Fleet manager also has trips.manage.
    manager = await _invite_and_login(client, token_a, "manager@trip.in", "fleet_manager")
    manager_assign = await client.post(
        f"/api/v1/trips/{trip_id}/assign",
        json={"driver_id": driver_a["id"]},
        headers=bearer(manager["access_token"]),
    )
    assert manager_assign.status_code == 200, manager_assign.text

    # Viewer can read trips but cannot create or assign.
    viewer = await _invite_and_login(client, token_a, "viewer@trip.in", "viewer")
    viewer_headers = bearer(viewer["access_token"])
    assert "trips.manage" not in viewer["permissions"]
    assert (await client.get("/api/v1/trips", headers=viewer_headers)).status_code == 200
    denied_create = await client.post(
        "/api/v1/trips", json=_manual_trip_payload(vehicle_a["id"]), headers=viewer_headers
    )
    assert denied_create.status_code == 403
    denied_assign = await client.post(
        f"/api/v1/trips/{trip_id}/assign",
        json={"driver_id": driver_a["id"]},
        headers=viewer_headers,
    )
    assert denied_assign.status_code == 403

    # Tenant B cannot see or change tenant A's trip and cannot use A's driver/vehicle.
    assert (await client.get(f"/api/v1/trips/{trip_id}", headers=headers_b)).status_code == 404
    assert (
        await client.post(
            f"/api/v1/trips/{trip_id}/assign",
            json={"driver_id": driver_b["id"]},
            headers=headers_b,
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/trips/{trip_id}/assign",
            json={"driver_id": driver_b["id"]},
            headers=headers_a,
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/trips/{trip_id}/assign",
            json={"vehicle_id": vehicle_b["id"]},
            headers=headers_a,
        )
    ).status_code == 404
    assert (
        await client.post(
            "/api/v1/trips",
            json=_manual_trip_payload(vehicle_a["id"], driver_a["id"]),
            headers=headers_b,
        )
    ).status_code == 404
    assert (await client.get("/api/v1/trips", headers=headers_b)).json()["total"] == 0

    # The saved trip still belongs to tenant A with A's driver.
    assert company_a["id"] == session_a["active_company_id"]
    assert fetch_one(
        "SELECT driver_id FROM trips WHERE id = %s", (uuid.UUID(trip_id),)
    ) == (uuid.UUID(driver_a["id"]),)
