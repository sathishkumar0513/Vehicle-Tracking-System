"""Tracking read API tests: current positions, history, route and tenant isolation."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import psycopg

from app.services.ingestion_service import ingest_traccar_position
from tests.db_utils import fetch_one, owner_dsn
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok, register_device

NOW = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)

CURRENT_FIELDS = {
    "vehicle_id",
    "registration_number",
    "category_code",
    "device_id",
    "fix_time",
    "latitude",
    "longitude",
    "speed_kmh",
    "course",
    "ignition",
    "motion",
    "status",
    "last_received_at",
}
POSITION_FIELDS = {
    "id",
    "device_id",
    "vehicle_id",
    "fix_time",
    "received_at",
    "latitude",
    "longitude",
    "speed_kmh",
    "course",
    "altitude",
    "accuracy",
    "ignition",
    "motion",
    "battery_voltage",
    "external_power",
    "source",
}
ROUTE_POINT_FIELDS = {"fix_time", "latitude", "longitude", "speed_kmh", "course", "ignition"}


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def make_position(
    *,
    position_id: int,
    traccar_device_id: int,
    fix_time: datetime,
    latitude: float = 12.9716,
    longitude: float = 77.5946,
    speed: float | None = 10.0,
    course: float | None = 90.0,
    attributes: dict | None = None,
) -> dict:
    payload: dict[str, object] = {
        "id": position_id,
        "deviceId": traccar_device_id,
        "fixTime": iso(fix_time),
        "latitude": latitude,
        "longitude": longitude,
        "attributes": attributes or {},
    }
    if speed is not None:
        payload["speed"] = speed
    if course is not None:
        payload["course"] = course
    return payload


async def _company(client, platform_admin, *, email: str, name: str = "Tracking Co"):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name=name, admin_email=email
    )
    session = await login_ok(client, email)
    return company, session


async def _vehicle_with_device(
    client,
    token: str,
    *,
    registration: str,
    imei: str,
    traccar_device_id: int,
    category: str = "bus",
) -> tuple[dict, dict]:
    vehicle = await create_vehicle(
        client, token, registration_number=registration, category=category
    )
    device = await register_device(client, token, imei=imei)
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE gps_devices SET traccar_device_id = %s WHERE id = %s",
            (traccar_device_id, uuid.UUID(device["id"])),
        )
    return vehicle, device


async def _assign(client, token: str, device_id: str, vehicle_id: str) -> None:
    response = await client.post(
        f"/api/v1/devices/{device_id}/assign",
        json={"vehicle_id": vehicle_id},
        headers=bearer(token),
    )
    assert response.status_code == 200, response.text


async def _invite_and_login(client, admin_token: str, *, email: str, role: str) -> dict:
    password = "MemberPass123!"
    response = await client.post(
        "/api/v1/users/invite",
        json={
            "email": email,
            "role": role,
            "full_name": f"{role} User",
            "password": password,
        },
        headers=bearer(admin_token),
    )
    assert response.status_code == 201, response.text
    return await login_ok(client, email, password)


async def test_current_positions_list_filters_and_roles(client, platform_admin):
    _, session = await _company(client, platform_admin, email="tracking@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_with_device(
        client, token, registration="KA01TC0001", imei="911111111111111", traccar_device_id=801
    )
    await _assign(client, token, device["id"], vehicle["id"])

    empty = await client.get("/api/v1/tracking/current", headers=headers)
    assert empty.status_code == 200
    assert empty.json() == []

    first = await ingest_traccar_position(
        make_position(
            position_id=8101,
            traccar_device_id=801,
            fix_time=NOW - timedelta(seconds=30),
            speed=10.0,
            course=90.0,
            attributes={"ignition": True, "motion": True, "batteryVoltage": 12.6},
        ),
        now=NOW,
    )
    assert first.status == "ingested"

    listed = await client.get("/api/v1/tracking/current", headers=headers)
    assert listed.status_code == 200, listed.text
    items = listed.json()
    assert len(items) == 1
    item = items[0]
    assert set(item) == CURRENT_FIELDS
    assert item["vehicle_id"] == vehicle["id"]
    assert item["registration_number"] == "KA01TC0001"
    assert item["category_code"] == "bus"
    assert item["device_id"] == device["id"]
    assert parse_dt(item["fix_time"]) == NOW - timedelta(seconds=30)
    assert item["latitude"] == 12.9716
    assert item["longitude"] == 77.5946
    assert item["speed_kmh"] == 18.52
    assert item["course"] == 90.0
    assert item["ignition"] is True
    assert item["motion"] is True
    assert item["status"] == "moving"
    assert parse_dt(item["last_received_at"]) == NOW

    moving = await client.get(
        "/api/v1/tracking/current", params={"status": "moving"}, headers=headers
    )
    assert [row["vehicle_id"] for row in moving.json()] == [vehicle["id"]]
    stopped = await client.get(
        "/api/v1/tracking/current", params={"status": "stopped"}, headers=headers
    )
    assert stopped.json() == []
    offline = await client.get(
        "/api/v1/tracking/current", params={"status": "offline"}, headers=headers
    )
    assert offline.json() == []
    invalid_status = await client.get(
        "/api/v1/tracking/current", params={"status": "lost"}, headers=headers
    )
    assert invalid_status.status_code == 400
    assert invalid_status.json()["error"]["code"] == "invalid_status"

    by_vehicle = await client.get(
        "/api/v1/tracking/current", params={"vehicle_id": vehicle["id"]}, headers=headers
    )
    assert [row["vehicle_id"] for row in by_vehicle.json()] == [vehicle["id"]]
    unknown_vehicle = await client.get(
        "/api/v1/tracking/current", params={"vehicle_id": str(uuid.uuid4())}, headers=headers
    )
    assert unknown_vehicle.status_code == 404

    # A newer stopped fix replaces the current position.
    second = await ingest_traccar_position(
        make_position(
            position_id=8102,
            traccar_device_id=801,
            fix_time=NOW - timedelta(seconds=5),
            latitude=12.98,
            longitude=77.61,
            speed=0.0,
            course=180.0,
            attributes={"ignition": True},
        ),
        now=NOW,
    )
    assert second.status == "ingested"
    assert second.current_updated is True
    refreshed = await client.get("/api/v1/tracking/current", headers=headers)
    latest = refreshed.json()[0]
    assert latest["status"] == "stopped"
    assert latest["latitude"] == 12.98
    assert latest["longitude"] == 77.61
    assert latest["speed_kmh"] == 0.0
    assert latest["course"] == 180.0
    assert latest["motion"] is None
    assert parse_dt(latest["fix_time"]) == NOW - timedelta(seconds=5)
    stopped_now = await client.get(
        "/api/v1/tracking/current", params={"status": "stopped"}, headers=headers
    )
    assert len(stopped_now.json()) == 1
    assert (
        await client.get("/api/v1/tracking/current", params={"status": "moving"}, headers=headers)
    ).json() == []

    # All company roles have tracking.read; a platform admin without a company does not.
    for role in ("fleet_manager", "dispatcher", "viewer"):
        member = await _invite_and_login(
            client, token, email=f"{role}@tracking.in", role=role
        )
        allowed = await client.get(
            "/api/v1/tracking/current", headers=bearer(member["access_token"])
        )
        assert allowed.status_code == 200, role
        assert len(allowed.json()) == 1
    platform_call = await client.get(
        "/api/v1/tracking/current", headers=bearer(platform_admin["access_token"])
    )
    assert platform_call.status_code == 403
    assert platform_call.json()["error"]["code"] == "forbidden"


async def test_current_position_follows_device_assignment_changes(client, platform_admin):
    _, session = await _company(client, platform_admin, email="trackassign@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle_1 = await create_vehicle(client, token, registration_number="KA01AS0001")
    vehicle_2 = await create_vehicle(
        client, token, registration_number="KA01AS0002", category="car"
    )
    device = await register_device(client, token, imei="922222222222222")
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE gps_devices SET traccar_device_id = %s WHERE id = %s",
            (802, uuid.UUID(device["id"])),
        )
    await _assign(client, token, device["id"], vehicle_1["id"])

    first = await ingest_traccar_position(
        make_position(
            position_id=8201,
            traccar_device_id=802,
            fix_time=NOW - timedelta(seconds=20),
            latitude=12.97,
            longitude=77.59,
        ),
        now=NOW,
    )
    assert first.status == "ingested"
    listed = await client.get("/api/v1/tracking/current", headers=headers)
    assert listed.json()[0]["vehicle_id"] == vehicle_1["id"]
    assert listed.json()[0]["registration_number"] == "KA01AS0001"

    unassign = await client.post(f"/api/v1/devices/{device['id']}/unassign", headers=headers)
    assert unassign.status_code == 204
    assert fetch_one(
        "SELECT vehicle_id FROM current_positions WHERE device_id = %s",
        (uuid.UUID(device["id"]),),
    ) == (None,)
    assert (await client.get("/api/v1/tracking/current", headers=headers)).json() == []
    history = await client.get(
        "/api/v1/tracking/positions",
        params={
            "device_id": device["id"],
            "from": iso(NOW - timedelta(minutes=5)),
            "to": iso(NOW),
        },
        headers=headers,
    )
    assert history.status_code == 200
    assert history.json()["items"][0]["vehicle_id"] == vehicle_1["id"]

    await _assign(client, token, device["id"], vehicle_2["id"])
    moved = await client.get("/api/v1/tracking/current", headers=headers)
    assert len(moved.json()) == 1
    assert moved.json()[0]["vehicle_id"] == vehicle_2["id"]
    assert moved.json()[0]["registration_number"] == "KA01AS0002"
    assert moved.json()[0]["category_code"] == "car"
    assert moved.json()[0]["latitude"] == 12.97
    assert parse_dt(moved.json()[0]["fix_time"]) == NOW - timedelta(seconds=20)
    assert fetch_one(
        "SELECT vehicle_id FROM current_positions WHERE device_id = %s",
        (uuid.UUID(device["id"]),),
    ) == (uuid.UUID(vehicle_2["id"]),)

    second = await ingest_traccar_position(
        make_position(
            position_id=8202,
            traccar_device_id=802,
            fix_time=NOW - timedelta(seconds=5),
            latitude=13.1,
            longitude=77.7,
            speed=0.0,
        ),
        now=NOW,
    )
    assert second.status == "ingested"
    # History keeps the vehicle that was assigned at the time of each fix.
    assert fetch_one(
        "SELECT vehicle_id FROM positions WHERE id = %s", (first.position_id,)
    ) == (uuid.UUID(vehicle_1["id"]),)
    assert fetch_one(
        "SELECT vehicle_id FROM positions WHERE id = %s", (second.position_id,)
    ) == (uuid.UUID(vehicle_2["id"]),)
    latest = (await client.get("/api/v1/tracking/current", headers=headers)).json()[0]
    assert latest["vehicle_id"] == vehicle_2["id"]
    assert latest["latitude"] == 13.1
    assert latest["status"] == "stopped"


async def test_position_history_pagination_order_filters_and_errors(client, platform_admin):
    _, session = await _company(client, platform_admin, email="history@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_with_device(
        client, token, registration="KA01HS0001", imei="933333333333333", traccar_device_id=803
    )
    await _assign(client, token, device["id"], vehicle["id"])

    fixtures = [
        (8301, 30, 12.90, 10.0, {"ignition": True, "motion": True, "batteryVoltage": 12.4}),
        (8302, 20, 12.91, 0.0, {"ignition": True, "motion": False}),
        (8303, 10, 12.92, 20.0, {"ignition": True, "motion": True}),
    ]
    results = []
    for position_id, seconds_ago, latitude, speed, attributes in fixtures:
        result = await ingest_traccar_position(
            make_position(
                position_id=position_id,
                traccar_device_id=803,
                fix_time=NOW - timedelta(seconds=seconds_ago),
                latitude=latitude,
                speed=speed,
                attributes=attributes,
            ),
            now=NOW,
        )
        assert result.status == "ingested"
        results.append(result)
    window = {
        "vehicle_id": vehicle["id"],
        "from": iso(NOW - timedelta(seconds=60)),
        "to": iso(NOW),
    }

    response = await client.get("/api/v1/tracking/positions", params=window, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 100
    items = body["items"]
    assert [parse_dt(row["fix_time"]) for row in items] == [
        NOW - timedelta(seconds=10),
        NOW - timedelta(seconds=20),
        NOW - timedelta(seconds=30),
    ]
    assert all(set(row) == POSITION_FIELDS for row in items)
    newest = items[0]
    assert newest["id"] == str(results[2].position_id)
    assert newest["device_id"] == device["id"]
    assert newest["vehicle_id"] == vehicle["id"]
    assert newest["latitude"] == 12.92
    assert newest["longitude"] == 77.5946
    assert newest["speed_kmh"] == 37.04
    assert newest["course"] == 90.0
    assert newest["altitude"] is None
    assert newest["accuracy"] is None
    assert newest["ignition"] is True
    assert newest["motion"] is True
    assert newest["battery_voltage"] is None
    assert newest["external_power"] is None
    assert newest["source"] == "traccar"
    assert parse_dt(newest["received_at"]) == NOW
    middle = items[1]
    assert middle["speed_kmh"] == 0.0
    assert middle["motion"] is False

    page_1 = await client.get(
        "/api/v1/tracking/positions",
        params={**window, "page_size": 2, "page": 1},
        headers=headers,
    )
    page_2 = await client.get(
        "/api/v1/tracking/positions",
        params={**window, "page_size": 2, "page": 2},
        headers=headers,
    )
    page_3 = await client.get(
        "/api/v1/tracking/positions",
        params={**window, "page_size": 2, "page": 3},
        headers=headers,
    )
    assert page_1.json()["total"] == 3
    assert [row["id"] for row in page_1.json()["items"]] == [
        str(results[2].position_id),
        str(results[1].position_id),
    ]
    assert page_2.json()["total"] == 3
    assert [row["id"] for row in page_2.json()["items"]] == [str(results[0].position_id)]
    assert page_3.json()["items"] == []
    assert page_3.json()["total"] == 3

    # Bounds are inclusive.
    inclusive = await client.get(
        "/api/v1/tracking/positions",
        params={
            "vehicle_id": vehicle["id"],
            "from": iso(NOW - timedelta(seconds=20)),
            "to": iso(NOW),
        },
        headers=headers,
    )
    assert [row["id"] for row in inclusive.json()["items"]] == [
        str(results[2].position_id),
        str(results[1].position_id),
    ]
    narrow = await client.get(
        "/api/v1/tracking/positions",
        params={
            "vehicle_id": vehicle["id"],
            "from": iso(NOW - timedelta(seconds=45)),
            "to": iso(NOW - timedelta(seconds=25)),
        },
        headers=headers,
    )
    assert [row["id"] for row in narrow.json()["items"]] == [str(results[0].position_id)]
    before = await client.get(
        "/api/v1/tracking/positions",
        params={
            "vehicle_id": vehicle["id"],
            "from": iso(NOW - timedelta(minutes=5)),
            "to": iso(NOW - timedelta(seconds=60)),
        },
        headers=headers,
    )
    assert before.json()["items"] == []
    assert before.json()["total"] == 0

    without_vehicle = {"from": window["from"], "to": window["to"]}
    by_device = await client.get(
        "/api/v1/tracking/positions",
        params={"device_id": device["id"], **without_vehicle},
        headers=headers,
    )
    assert by_device.json()["total"] == 3
    both = await client.get(
        "/api/v1/tracking/positions",
        params={"device_id": device["id"], **window},
        headers=headers,
    )
    assert both.json()["total"] == 3

    # Validation and lookup errors.
    missing_from = await client.get(
        "/api/v1/tracking/positions",
        params={"vehicle_id": vehicle["id"], "to": iso(NOW)},
        headers=headers,
    )
    assert missing_from.status_code == 422
    missing_to = await client.get(
        "/api/v1/tracking/positions",
        params={"vehicle_id": vehicle["id"], "from": iso(NOW - timedelta(minutes=5))},
        headers=headers,
    )
    assert missing_to.status_code == 422
    same = await client.get(
        "/api/v1/tracking/positions",
        params={"vehicle_id": vehicle["id"], "from": iso(NOW), "to": iso(NOW)},
        headers=headers,
    )
    reversed_range = await client.get(
        "/api/v1/tracking/positions",
        params={
            "vehicle_id": vehicle["id"],
            "from": iso(NOW),
            "to": iso(NOW - timedelta(seconds=1)),
        },
        headers=headers,
    )
    too_long = await client.get(
        "/api/v1/tracking/positions",
        params={
            "vehicle_id": vehicle["id"],
            "from": iso(NOW - timedelta(days=32)),
            "to": iso(NOW),
        },
        headers=headers,
    )
    for error in (same, reversed_range, too_long):
        assert error.status_code == 400, error.text
        assert error.json()["error"]["code"] == "invalid_time_range"
    no_scope = await client.get(
        "/api/v1/tracking/positions",
        params={"from": iso(NOW - timedelta(minutes=5)), "to": iso(NOW)},
        headers=headers,
    )
    assert no_scope.status_code == 400
    assert no_scope.json()["error"]["code"] == "scope_required"
    unknown_vehicle = await client.get(
        "/api/v1/tracking/positions",
        params={
            "vehicle_id": str(uuid.uuid4()),
            "from": iso(NOW - timedelta(minutes=5)),
            "to": iso(NOW),
        },
        headers=headers,
    )
    assert unknown_vehicle.status_code == 404
    unknown_device = await client.get(
        "/api/v1/tracking/positions",
        params={
            "device_id": str(uuid.uuid4()),
            "from": iso(NOW - timedelta(minutes=5)),
            "to": iso(NOW),
        },
        headers=headers,
    )
    assert unknown_device.status_code == 404
    bad_uuid = await client.get(
        "/api/v1/tracking/positions",
        params={
            "vehicle_id": "not-a-uuid",
            "from": iso(NOW - timedelta(minutes=5)),
            "to": iso(NOW),
        },
        headers=headers,
    )
    assert bad_uuid.status_code == 422


async def test_history_by_device_includes_unassigned_positions(client, platform_admin):
    _, session = await _company(client, platform_admin, email="unassigned@co.in")
    token = session["access_token"]
    headers = bearer(token)
    device = await register_device(client, token, imei="944444444444444")
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE gps_devices SET traccar_device_id = %s WHERE id = %s",
            (804, uuid.UUID(device["id"])),
        )
    result = await ingest_traccar_position(
        make_position(
            position_id=8401,
            traccar_device_id=804,
            fix_time=NOW - timedelta(seconds=15),
            latitude=12.5,
            longitude=77.4,
        ),
        now=NOW,
    )
    assert result.status == "ingested"
    history = await client.get(
        "/api/v1/tracking/positions",
        params={
            "device_id": device["id"],
            "from": iso(NOW - timedelta(minutes=5)),
            "to": iso(NOW),
        },
        headers=headers,
    )
    assert history.status_code == 200, history.text
    assert history.json()["total"] == 1
    assert history.json()["items"][0]["vehicle_id"] is None
    current = await client.get("/api/v1/tracking/current", headers=headers)
    assert current.json() == []

    # Assigning the device attaches its last known position to that vehicle.
    vehicle = await create_vehicle(client, token, registration_number="KA01UN0001")
    await _assign(client, token, device["id"], vehicle["id"])
    current = await client.get("/api/v1/tracking/current", headers=headers)
    assert len(current.json()) == 1
    assert current.json()[0]["vehicle_id"] == vehicle["id"]
    assert current.json()[0]["latitude"] == 12.5


async def test_route_returns_simplified_points_in_time_order(client, platform_admin):
    _, session = await _company(client, platform_admin, email="route@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_with_device(
        client, token, registration="KA01RT0001", imei="955555555555555", traccar_device_id=805
    )
    await _assign(client, token, device["id"], vehicle["id"])
    coords = [
        (12.9700, 77.5900),
        (12.9710, 77.5900),
        (12.9720, 77.5900),
        (12.9720, 77.5920),
        (12.9725, 77.5920),
        (12.9730, 77.5920),
    ]
    first_result = None
    for index, (latitude, longitude) in enumerate(coords):
        result = await ingest_traccar_position(
            make_position(
                position_id=8501 + index,
                traccar_device_id=805,
                fix_time=NOW - timedelta(seconds=60 - index * 10),
                latitude=latitude,
                longitude=longitude,
                speed=10.0 if index < 3 else 0.0,
                course=float(index * 10),
                attributes={"ignition": True},
            ),
            now=NOW,
        )
        assert result.status == "ingested"
        if index == 0:
            first_result = result
    window = {
        "vehicle_id": vehicle["id"],
        "from": iso(NOW - timedelta(seconds=120)),
        "to": iso(NOW),
    }
    response = await client.get("/api/v1/tracking/route", params=window, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert set(body) == {
        "vehicle_id",
        "registration_number",
        "from",
        "to",
        "raw_point_count",
        "point_count",
        "points",
    }
    assert body["vehicle_id"] == vehicle["id"]
    assert body["registration_number"] == "KA01RT0001"
    assert parse_dt(body["from"]) == NOW - timedelta(seconds=120)
    assert parse_dt(body["to"]) == NOW
    assert body["raw_point_count"] == 6
    assert body["point_count"] == 4
    points = body["points"]
    assert all(set(point) == ROUTE_POINT_FIELDS for point in points)
    assert [(p["latitude"], p["longitude"]) for p in points] == [
        coords[0],
        coords[2],
        coords[3],
        coords[5],
    ]
    assert [parse_dt(p["fix_time"]) for p in points] == [
        NOW - timedelta(seconds=60),
        NOW - timedelta(seconds=40),
        NOW - timedelta(seconds=30),
        NOW - timedelta(seconds=10),
    ]
    assert points[0]["speed_kmh"] == 18.52
    assert points[0]["course"] == 0.0
    assert points[0]["ignition"] is True
    assert points[2]["speed_kmh"] == 0.0
    assert points[2]["course"] == 30.0

    # Range subset filters positions and keeps the requested endpoints.
    subset = await client.get(
        "/api/v1/tracking/route",
        params={
            "vehicle_id": vehicle["id"],
            "from": iso(NOW - timedelta(seconds=50)),
            "to": iso(NOW - timedelta(seconds=20)),
        },
        headers=headers,
    )
    assert subset.status_code == 200
    assert subset.json()["raw_point_count"] == 4
    subset_points = subset.json()["points"]
    assert parse_dt(subset_points[0]["fix_time"]) == NOW - timedelta(seconds=50)
    assert parse_dt(subset_points[-1]["fix_time"]) == NOW - timedelta(seconds=20)

    empty = await client.get(
        "/api/v1/tracking/route",
        params={
            "vehicle_id": vehicle["id"],
            "from": iso(NOW + timedelta(hours=1)),
            "to": iso(NOW + timedelta(hours=2)),
        },
        headers=headers,
    )
    assert empty.status_code == 200
    empty_body = empty.json()
    assert empty_body["raw_point_count"] == 0
    assert empty_body["point_count"] == 0
    assert empty_body["points"] == []
    assert fetch_one(
        "SELECT vehicle_id FROM positions WHERE id = %s", (first_result.position_id,)
    ) == (uuid.UUID(vehicle["id"]),)


async def test_route_collapses_duplicate_fixes_and_validates_range(client, platform_admin):
    _, session = await _company(client, platform_admin, email="routedupe@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_with_device(
        client, token, registration="KA01RD0001", imei="966666666666666", traccar_device_id=806
    )
    await _assign(client, token, device["id"], vehicle["id"])
    for offset, seconds_ago in enumerate((20, 10)):
        result = await ingest_traccar_position(
            make_position(
                position_id=8601 + offset,
                traccar_device_id=806,
                fix_time=NOW - timedelta(seconds=seconds_ago),
                latitude=12.97,
                longitude=77.59,
            ),
            now=NOW,
        )
        assert result.status == "ingested"
    params = {
        "vehicle_id": vehicle["id"],
        "from": iso(NOW - timedelta(minutes=5)),
        "to": iso(NOW),
    }
    response = await client.get("/api/v1/tracking/route", params=params, headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["raw_point_count"] == 2
    assert body["point_count"] == 1
    assert body["points"][0]["latitude"] == 12.97
    assert parse_dt(body["points"][0]["fix_time"]) == NOW - timedelta(seconds=20)

    missing_vehicle = await client.get(
        "/api/v1/tracking/route",
        params={"from": iso(NOW - timedelta(minutes=5)), "to": iso(NOW)},
        headers=headers,
    )
    assert missing_vehicle.status_code == 422
    same = await client.get(
        "/api/v1/tracking/route",
        params={"vehicle_id": vehicle["id"], "from": iso(NOW), "to": iso(NOW)},
        headers=headers,
    )
    too_long = await client.get(
        "/api/v1/tracking/route",
        params={
            "vehicle_id": vehicle["id"],
            "from": iso(NOW - timedelta(days=8)),
            "to": iso(NOW),
        },
        headers=headers,
    )
    for error in (same, too_long):
        assert error.status_code == 400, error.text
        assert error.json()["error"]["code"] == "invalid_time_range"
    unknown = await client.get(
        "/api/v1/tracking/route",
        params={
            "vehicle_id": str(uuid.uuid4()),
            "from": params["from"],
            "to": params["to"],
        },
        headers=headers,
    )
    assert unknown.status_code == 404


async def test_tracking_reads_are_tenant_isolated(client, platform_admin):
    _, session_a = await _company(
        client, platform_admin, email="tracka@co.in", name="Tracking A"
    )
    _, session_b = await _company(
        client, platform_admin, email="trackb@co.in", name="Tracking B"
    )
    token_a = session_a["access_token"]
    token_b = session_b["access_token"]
    headers_a = bearer(token_a)
    headers_b = bearer(token_b)
    vehicle_a, device_a = await _vehicle_with_device(
        client, token_a, registration="KA01TA0001", imei="971111111111111", traccar_device_id=807
    )
    vehicle_b, device_b = await _vehicle_with_device(
        client, token_b, registration="KA01TB0001", imei="972222222222222", traccar_device_id=808
    )
    await _assign(client, token_a, device_a["id"], vehicle_a["id"])
    await _assign(client, token_b, device_b["id"], vehicle_b["id"])
    res_a = await ingest_traccar_position(
        make_position(
            position_id=8701,
            traccar_device_id=807,
            fix_time=NOW - timedelta(seconds=20),
            latitude=12.1,
            longitude=77.1,
        ),
        now=NOW,
    )
    res_b = await ingest_traccar_position(
        make_position(
            position_id=8702,
            traccar_device_id=808,
            fix_time=NOW - timedelta(seconds=10),
            latitude=13.2,
            longitude=78.2,
        ),
        now=NOW,
    )
    assert res_a.status == "ingested"
    assert res_b.status == "ingested"
    window = {"from": iso(NOW - timedelta(minutes=5)), "to": iso(NOW)}

    current_a = await client.get("/api/v1/tracking/current", headers=headers_a)
    current_b = await client.get("/api/v1/tracking/current", headers=headers_b)
    assert [row["vehicle_id"] for row in current_a.json()] == [vehicle_a["id"]]
    assert [row["vehicle_id"] for row in current_b.json()] == [vehicle_b["id"]]

    # Tenant B cannot read tenant A's vehicle or device tracking by ID.
    cross_current = await client.get(
        "/api/v1/tracking/current", params={"vehicle_id": vehicle_a["id"]}, headers=headers_b
    )
    cross_history_vehicle = await client.get(
        "/api/v1/tracking/positions",
        params={"vehicle_id": vehicle_a["id"], **window},
        headers=headers_b,
    )
    cross_history_device = await client.get(
        "/api/v1/tracking/positions",
        params={"device_id": device_a["id"], **window},
        headers=headers_b,
    )
    cross_route = await client.get(
        "/api/v1/tracking/route",
        params={"vehicle_id": vehicle_a["id"], **window},
        headers=headers_b,
    )
    assert cross_current.status_code == 404
    assert cross_history_vehicle.status_code == 404
    assert cross_history_device.status_code == 404
    assert cross_route.status_code == 404

    # Own history never includes the other tenant's positions.
    own_history = await client.get(
        "/api/v1/tracking/positions",
        params={"device_id": device_b["id"], **window},
        headers=headers_b,
    )
    assert own_history.status_code == 200
    assert [row["id"] for row in own_history.json()["items"]] == [str(res_b.position_id)]
    assert fetch_one("SELECT count(*) FROM positions") == (2,)

    # A platform admin without an active company cannot read tracking.
    platform_current = await client.get(
        "/api/v1/tracking/current", headers=bearer(platform_admin["access_token"])
    )
    assert platform_current.status_code == 403
