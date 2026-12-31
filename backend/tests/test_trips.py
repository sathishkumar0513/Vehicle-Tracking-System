"""Trip detection, trip read APIs, trip RLS and tenant isolation tests."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from app.services.ingestion_service import ingest_traccar_position
from app.services.trip_service import haversine_km
from tests.db_utils import app_connection, fetch_all, fetch_one, owner_dsn
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok, register_device

NOW = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)

TRIP_FIELDS = {
    "id",
    "vehicle_id",
    "registration_number",
    "device_id",
    "driver_id",
    "driver_name",
    "status",
    "start_time",
    "end_time",
    "start_position_id",
    "end_position_id",
    "start_address",
    "end_address",
    "distance_km",
    "duration_seconds",
    "moving_seconds",
    "stoppage_seconds",
    "avg_speed_kmh",
    "max_speed_kmh",
    "created_at",
    "updated_at",
}
POINT_FIELDS = {
    "id",
    "sequence",
    "position_id",
    "fix_time",
    "latitude",
    "longitude",
    "speed_kmh",
    "ignition",
}
EVENT_FIELDS = {"id", "event_type", "occurred_at", "position_id", "details"}
PAGE_FIELDS = {"items", "total", "page", "page_size"}


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def _company(client, platform_admin, *, email: str, name: str = "Trip Co"):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name=name, admin_email=email
    )
    session = await login_ok(client, email)
    return company, session


async def _vehicle_device(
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


def _payload(
    *,
    position_id: int,
    traccar_device_id: int,
    fix_time: datetime,
    latitude: float = 12.9716,
    longitude: float = 77.5946,
    speed_knots: float | None = 10.0,
    ignition: bool | None = True,
    motion: bool | None = None,
    course: float | None = 90.0,
) -> dict:
    attributes: dict[str, object] = {}
    if ignition is not None:
        attributes["ignition"] = ignition
    if motion is not None:
        attributes["motion"] = motion
    payload: dict[str, object] = {
        "id": position_id,
        "deviceId": traccar_device_id,
        "fixTime": iso(fix_time),
        "latitude": latitude,
        "longitude": longitude,
        "attributes": attributes,
    }
    if speed_knots is not None:
        payload["speed"] = speed_knots
    if course is not None:
        payload["course"] = course
    return payload


async def _ingest(
    *,
    position_id: int,
    traccar_device_id: int,
    fix_time: datetime,
    **kwargs,
):
    result = await ingest_traccar_position(
        _payload(
            position_id=position_id,
            traccar_device_id=traccar_device_id,
            fix_time=fix_time,
            **kwargs,
        ),
        now=fix_time + timedelta(seconds=1),
    )
    assert result.status == "ingested", result
    return result


async def _trip_rows(vehicle_id: str) -> list[tuple]:
    return fetch_all(
        "SELECT id, status, start_time, end_time, distance_km FROM trips "
        "WHERE vehicle_id = %s ORDER BY start_time ASC",
        (uuid.UUID(vehicle_id),),
    )


async def _list_trips(client, headers, **params):
    return await client.get("/api/v1/trips", params=params, headers=headers)


def test_haversine_distance_known_values():
    assert haversine_km(12.9716, 77.5946, 12.9716, 77.5946) == 0.0
    assert haversine_km(0.0, 0.0, 0.0, 1.0) == pytest.approx(111.1949, abs=0.01)
    assert haversine_km(12.9716, 77.5946, 12.9816, 77.5946) == pytest.approx(
        1.11195, abs=1e-4
    )
    assert haversine_km(12.9716, 77.5946, 12.9716, 77.6046) == pytest.approx(
        haversine_km(12.9716, 77.5946, 12.9716, 77.6046), abs=1e-9
    )
    assert haversine_km(12.9716, 77.5946, 12.9816, 77.6046) == pytest.approx(
        haversine_km(12.9816, 77.6046, 12.9716, 77.5946), abs=1e-9
    )


async def test_trip_lifecycle_metrics_points_and_events(client, platform_admin):
    _, session = await _company(client, platform_admin, email="triplife@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_device(
        client,
        token,
        registration="KA01TR0001",
        imei="711111111111111",
        traccar_device_id=901,
    )
    await _assign(client, token, device["id"], vehicle["id"])
    t0 = NOW

    p1 = await _ingest(
        position_id=9101,
        traccar_device_id=901,
        fix_time=t0,
        latitude=12.9716,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    p2 = await _ingest(
        position_id=9102,
        traccar_device_id=901,
        fix_time=t0 + timedelta(seconds=60),
        latitude=12.9816,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )

    ongoing = await _list_trips(client, headers, vehicle_id=vehicle["id"])
    assert ongoing.status_code == 200, ongoing.text
    body = ongoing.json()
    assert body["total"] == 1
    trip = body["items"][0]
    assert set(trip) == TRIP_FIELDS
    assert trip["status"] == "ongoing"
    assert trip["end_time"] is None
    assert trip["duration_seconds"] is None
    assert parse_dt(trip["start_time"]) == t0
    assert trip["start_position_id"] == str(p1.position_id)
    d1 = haversine_km(12.9716, 77.5946, 12.9816, 77.5946)
    assert trip["distance_km"] == pytest.approx(round(d1, 3), abs=1e-3)
    assert trip["moving_seconds"] == 60
    assert trip["stoppage_seconds"] == 0
    assert trip["max_speed_kmh"] == 18.52

    p3 = await _ingest(
        position_id=9103,
        traccar_device_id=901,
        fix_time=t0 + timedelta(seconds=120),
        latitude=12.9866,
        speed_knots=0.0,
        ignition=True,
        motion=False,
    )

    # An older fix is stored but does not reach trip detection.
    older = await ingest_traccar_position(
        _payload(
            position_id=9104,
            traccar_device_id=901,
            fix_time=t0 + timedelta(seconds=100),
            latitude=12.99,
            speed_knots=10.0,
            ignition=True,
        ),
        now=t0 + timedelta(seconds=125),
    )
    assert older.status == "ingested"
    assert older.current_updated is False

    detail_before = await client.get(
        f"/api/v1/trips/{trip['id']}", headers=headers
    )
    assert detail_before.status_code == 200, detail_before.text
    assert [point["sequence"] for point in detail_before.json()["points"]] == [1, 2, 3]

    p4 = await _ingest(
        position_id=9105,
        traccar_device_id=901,
        fix_time=t0 + timedelta(seconds=150),
        latitude=12.9866,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )

    listed = await _list_trips(client, headers, vehicle_id=vehicle["id"])
    assert listed.json()["total"] == 1
    item = listed.json()["items"][0]
    assert set(item) == TRIP_FIELDS
    d2 = haversine_km(12.9816, 77.5946, 12.9866, 77.5946)
    total_distance = d1 + d2
    assert item["status"] == "completed"
    assert item["registration_number"] == "KA01TR0001"
    assert item["vehicle_id"] == vehicle["id"]
    assert item["device_id"] == device["id"]
    assert parse_dt(item["start_time"]) == t0
    assert parse_dt(item["end_time"]) == t0 + timedelta(seconds=150)
    assert item["start_position_id"] == str(p1.position_id)
    assert item["end_position_id"] == str(p4.position_id)
    assert item["start_address"] is None
    assert item["end_address"] is None
    assert item["distance_km"] == pytest.approx(round(total_distance, 3), abs=1e-3)
    assert item["duration_seconds"] == 150
    assert item["moving_seconds"] == 120
    assert item["stoppage_seconds"] == 30
    expected_avg = round(round(total_distance, 3) / (120 / 3600.0), 2)
    assert item["avg_speed_kmh"] == pytest.approx(expected_avg, abs=0.01)
    assert item["max_speed_kmh"] == 18.52
    assert item["created_at"] is not None
    assert item["updated_at"] is not None

    detail = await client.get(f"/api/v1/trips/{trip['id']}", headers=headers)
    assert detail.status_code == 200, detail.text
    data = detail.json()
    assert set(data) == TRIP_FIELDS | {"points", "events"}
    assert data["status"] == "completed"
    assert data["distance_km"] == item["distance_km"]

    points = data["points"]
    assert len(points) == 4
    assert all(set(point) == POINT_FIELDS for point in points)
    assert [point["sequence"] for point in points] == [1, 2, 3, 4]
    assert [point["position_id"] for point in points] == [
        str(p1.position_id),
        str(p2.position_id),
        str(p3.position_id),
        str(p4.position_id),
    ]
    assert [parse_dt(point["fix_time"]) for point in points] == [
        t0,
        t0 + timedelta(seconds=60),
        t0 + timedelta(seconds=120),
        t0 + timedelta(seconds=150),
    ]
    assert [point["latitude"] for point in points] == [12.9716, 12.9816, 12.9866, 12.9866]
    assert [point["longitude"] for point in points] == [77.5946] * 4
    assert [point["speed_kmh"] for point in points] == [18.52, 18.52, 0.0, 0.0]
    assert [point["ignition"] for point in points] == [True, True, True, False]

    events = data["events"]
    assert len(events) == 2
    assert all(set(event) == EVENT_FIELDS for event in events)
    assert [event["event_type"] for event in events] == ["start", "end"]
    assert events[0]["occurred_at"] == iso(t0)
    assert events[0]["position_id"] == str(p1.position_id)
    assert events[0]["details"] == {}
    assert parse_dt(events[1]["occurred_at"]) == t0 + timedelta(seconds=150)
    assert events[1]["position_id"] == str(p4.position_id)
    assert events[1]["details"] == {"reason": "ignition_off"}

    # The closed trip is final; another qualifying fix starts a new trip.
    follow = await _ingest(
        position_id=9106,
        traccar_device_id=901,
        fix_time=t0 + timedelta(seconds=210),
        latitude=12.99,
        speed_knots=10.0,
        ignition=True,
    )
    rows = await _trip_rows(vehicle["id"])
    assert len(rows) == 2
    assert rows[0][1] == "completed"
    assert rows[1][1] == "ongoing"
    assert rows[1][3] is None
    assert follow.position_id is not None


async def test_short_trip_is_marked_invalid(client, platform_admin):
    _, session = await _company(client, platform_admin, email="tripshort@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_device(
        client,
        token,
        registration="KA01TR0002",
        imei="712222222222222",
        traccar_device_id=902,
    )
    await _assign(client, token, device["id"], vehicle["id"])
    t0 = NOW

    await _ingest(
        position_id=9201,
        traccar_device_id=902,
        fix_time=t0,
        latitude=12.9716,
        speed_knots=10.0,
        ignition=True,
    )
    await _ingest(
        position_id=9202,
        traccar_device_id=902,
        fix_time=t0 + timedelta(seconds=10),
        latitude=12.9717,
        speed_knots=0.0,
        ignition=False,
    )

    listed = await _list_trips(client, headers, vehicle_id=vehicle["id"])
    assert listed.status_code == 200, listed.text
    item = listed.json()["items"][0]
    distance = round(haversine_km(12.9716, 77.5946, 12.9717, 77.5946), 3)
    assert item["status"] == "invalid"
    assert item["distance_km"] == distance
    assert item["distance_km"] < 0.2
    assert item["duration_seconds"] == 10
    assert item["moving_seconds"] == 10
    assert item["stoppage_seconds"] == 0
    assert item["avg_speed_kmh"] == pytest.approx(
        round(distance / (10 / 3600.0), 2), abs=0.01
    )
    assert item["max_speed_kmh"] == 18.52

    detail = await client.get(f"/api/v1/trips/{item['id']}", headers=headers)
    assert detail.status_code == 200
    events = detail.json()["events"]
    assert [event["event_type"] for event in events] == ["start", "end"]
    assert events[1]["details"] == {"reason": "ignition_off"}
    assert len(detail.json()["points"]) == 2

    only_invalid = await _list_trips(client, headers, status="invalid")
    assert [row["id"] for row in only_invalid.json()["items"]] == [item["id"]]
    only_completed = await _list_trips(client, headers, status="completed")
    assert only_completed.json()["items"] == []
    assert only_completed.json()["total"] == 0


async def test_stationary_trip_closes_after_five_minutes(client, platform_admin):
    _, session = await _company(client, platform_admin, email="tripstop@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_device(
        client,
        token,
        registration="KA01TR0003",
        imei="713333333333333",
        traccar_device_id=903,
    )
    await _assign(client, token, device["id"], vehicle["id"])
    t0 = NOW

    first = await _ingest(
        position_id=9301,
        traccar_device_id=903,
        fix_time=t0,
        latitude=12.9716,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    await _ingest(
        position_id=9302,
        traccar_device_id=903,
        fix_time=t0 + timedelta(seconds=60),
        latitude=12.9770,
        speed_knots=0.0,
        ignition=True,
        motion=False,
    )
    # Four stationary minutes: still ongoing.
    for step in range(1, 5):
        await _ingest(
            position_id=9302 + step,
            traccar_device_id=903,
            fix_time=t0 + timedelta(seconds=60 + step * 60),
            latitude=12.9770,
            speed_knots=0.0,
            ignition=True,
            motion=False,
        )
    at_four = await _trip_rows(vehicle["id"])
    assert len(at_four) == 1
    assert at_four[0][1] == "ongoing"
    assert at_four[0][3] is None

    last = await _ingest(
        position_id=9307,
        traccar_device_id=903,
        fix_time=t0 + timedelta(seconds=360),
        latitude=12.9770,
        speed_knots=0.0,
        ignition=True,
        motion=False,
    )
    rows = await _trip_rows(vehicle["id"])
    assert len(rows) == 1
    trip_id = rows[0][0]
    assert rows[0][1] == "completed"
    assert rows[0][3] == t0 + timedelta(seconds=360)

    detail = await client.get(f"/api/v1/trips/{trip_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    data = detail.json()
    distance = haversine_km(12.9716, 77.5946, 12.9770, 77.5946)
    assert data["status"] == "completed"
    assert parse_dt(data["start_time"]) == t0
    assert parse_dt(data["end_time"]) == t0 + timedelta(seconds=360)
    assert data["start_position_id"] == str(first.position_id)
    assert data["end_position_id"] == str(last.position_id)
    assert data["distance_km"] == pytest.approx(round(distance, 3), abs=1e-3)
    assert data["duration_seconds"] == 360
    assert data["moving_seconds"] == 60
    assert data["stoppage_seconds"] == 300
    assert data["avg_speed_kmh"] == pytest.approx(
        round(round(distance, 3) / (60 / 3600.0), 2), abs=0.01
    )
    assert data["max_speed_kmh"] == 18.52
    assert len(data["points"]) == 7
    assert [point["sequence"] for point in data["points"]] == list(range(1, 8))
    assert [event["event_type"] for event in data["events"]] == ["start", "end"]
    assert data["events"][1]["details"] == {"reason": "stopped"}
    assert data["events"][1]["position_id"] == str(last.position_id)


async def test_movement_resets_stationary_timer(client, platform_admin):
    _, session = await _company(client, platform_admin, email="tripreset@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_device(
        client,
        token,
        registration="KA01TR0004",
        imei="714444444444444",
        traccar_device_id=904,
    )
    await _assign(client, token, device["id"], vehicle["id"])
    t0 = NOW

    await _ingest(
        position_id=9401,
        traccar_device_id=904,
        fix_time=t0,
        latitude=12.9716,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    # Ignition stays on while stopped; the stop timer starts at t0+60.
    await _ingest(
        position_id=9402,
        traccar_device_id=904,
        fix_time=t0 + timedelta(seconds=60),
        latitude=12.9716,
        speed_knots=0.0,
        ignition=True,
        motion=False,
    )
    await _ingest(
        position_id=9403,
        traccar_device_id=904,
        fix_time=t0 + timedelta(seconds=180),
        latitude=12.9716,
        speed_knots=0.0,
        ignition=True,
        motion=False,
    )
    # Movement clears the stop timer.
    await _ingest(
        position_id=9404,
        traccar_device_id=904,
        fix_time=t0 + timedelta(seconds=240),
        latitude=12.9770,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    # A new stop timer starts at t0+300.
    await _ingest(
        position_id=9405,
        traccar_device_id=904,
        fix_time=t0 + timedelta(seconds=300),
        latitude=12.9770,
        speed_knots=0.0,
        ignition=True,
        motion=False,
    )
    await _ingest(
        position_id=9406,
        traccar_device_id=904,
        fix_time=t0 + timedelta(seconds=480),
        latitude=12.9770,
        speed_knots=0.0,
        ignition=True,
        motion=False,
    )
    # 180 seconds stationary since t0+300: still ongoing.
    still = await _trip_rows(vehicle["id"])
    assert len(still) == 1
    assert still[0][1] == "ongoing"
    assert still[0][3] is None

    await _ingest(
        position_id=9407,
        traccar_device_id=904,
        fix_time=t0 + timedelta(seconds=600),
        latitude=12.9770,
        speed_knots=0.0,
        ignition=True,
        motion=False,
    )
    rows = await _trip_rows(vehicle["id"])
    assert len(rows) == 1
    assert rows[0][1] == "completed"
    assert rows[0][3] == t0 + timedelta(seconds=600)

    detail = await client.get(f"/api/v1/trips/{rows[0][0]}", headers=headers)
    data = detail.json()
    distance = haversine_km(12.9716, 77.5946, 12.9770, 77.5946)
    assert data["status"] == "completed"
    assert parse_dt(data["end_time"]) == t0 + timedelta(seconds=600)
    assert data["distance_km"] == pytest.approx(round(distance, 3), abs=1e-3)
    assert data["duration_seconds"] == 600
    assert data["moving_seconds"] == 120
    assert data["stoppage_seconds"] == 480
    assert [event["event_type"] for event in data["events"]] == ["start", "end"]
    assert data["events"][1]["details"] == {"reason": "stopped"}


async def test_gps_time_gap_closes_trip_without_gap_distance(client, platform_admin):
    _, session = await _company(client, platform_admin, email="tripgap@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_device(
        client,
        token,
        registration="KA01TR0005",
        imei="715555555555555",
        traccar_device_id=905,
    )
    await _assign(client, token, device["id"], vehicle["id"])
    t0 = NOW

    p1 = await _ingest(
        position_id=9501,
        traccar_device_id=905,
        fix_time=t0,
        latitude=12.9716,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    p2 = await _ingest(
        position_id=9502,
        traccar_device_id=905,
        fix_time=t0 + timedelta(seconds=60),
        latitude=12.9816,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    p3 = await _ingest(
        position_id=9503,
        traccar_device_id=905,
        fix_time=t0 + timedelta(seconds=361),
        latitude=12.9916,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )

    rows = await _trip_rows(vehicle["id"])
    assert len(rows) == 2
    first_id, first_status, first_start, first_end, first_distance = rows[0]
    assert first_status == "completed"
    assert first_start == t0
    assert first_end == t0 + timedelta(seconds=60)
    assert first_distance == pytest.approx(
        haversine_km(12.9716, 77.5946, 12.9816, 77.5946), abs=1e-3
    )
    second_id, second_status, second_start, second_end, second_distance = rows[1]
    assert second_status == "ongoing"
    assert second_start == t0 + timedelta(seconds=361)
    assert second_end is None
    assert second_distance == 0.0

    first = await client.get(f"/api/v1/trips/{first_id}", headers=headers)
    assert first.status_code == 200, first.text
    first_data = first.json()
    assert first_data["start_position_id"] == str(p1.position_id)
    assert first_data["end_position_id"] == str(p2.position_id)
    assert first_data["duration_seconds"] == 60
    assert first_data["moving_seconds"] == 60
    assert first_data["stoppage_seconds"] == 0
    assert len(first_data["points"]) == 2
    events = first_data["events"]
    assert [event["event_type"] for event in events] == ["start", "end", "gps_gap"]
    assert events[1]["details"] == {"reason": "gps_gap"}
    assert parse_dt(events[1]["occurred_at"]) == t0 + timedelta(seconds=60)
    assert events[1]["position_id"] == str(p2.position_id)
    gap_event = events[2]
    assert parse_dt(gap_event["occurred_at"]) == t0 + timedelta(seconds=361)
    assert gap_event["position_id"] == str(p3.position_id)
    gap_segment = haversine_km(12.9816, 77.5946, 12.9916, 77.5946)
    assert gap_event["details"]["gap_seconds"] == 301
    assert gap_event["details"]["previous_fix_time"] == iso(t0 + timedelta(seconds=60))
    assert gap_event["details"]["implied_speed_kmh"] == pytest.approx(
        round(gap_segment / (301 / 3600.0), 1), abs=0.1
    )
    # Distance across the gap is never added.
    assert first_data["distance_km"] == pytest.approx(
        round(haversine_km(12.9716, 77.5946, 12.9816, 77.5946), 3), abs=1e-3
    )

    second = await client.get(f"/api/v1/trips/{second_id}", headers=headers)
    second_data = second.json()
    assert second_data["status"] == "ongoing"
    assert second_data["start_position_id"] == str(p3.position_id)
    assert second_data["distance_km"] == 0.0
    assert len(second_data["points"]) == 1
    assert second_data["points"][0]["position_id"] == str(p3.position_id)
    assert [event["event_type"] for event in second_data["events"]] == ["start"]


async def test_implied_speed_over_limit_splits_trip(client, platform_admin):
    _, session = await _company(client, platform_admin, email="tripfast@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_device(
        client,
        token,
        registration="KA01TR0006",
        imei="716666666666666",
        traccar_device_id=906,
    )
    await _assign(client, token, device["id"], vehicle["id"])
    t0 = NOW

    await _ingest(
        position_id=9601,
        traccar_device_id=906,
        fix_time=t0,
        latitude=12.9716,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    jump = haversine_km(12.9716, 77.5946, 13.0716, 77.5946)
    implied = round(jump / (60 / 3600.0), 1)
    assert implied > 200
    p2 = await _ingest(
        position_id=9602,
        traccar_device_id=906,
        fix_time=t0 + timedelta(seconds=60),
        latitude=13.0716,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )

    rows = await _trip_rows(vehicle["id"])
    assert len(rows) == 2
    first_id, first_status, _, first_end, first_distance = rows[0]
    # The first trip had no movement before the jump, so it is invalid.
    assert first_status == "invalid"
    assert first_end == t0
    assert first_distance == 0.0
    second_id, second_status, second_start, _, _ = rows[1]
    assert second_status == "ongoing"
    assert second_start == t0 + timedelta(seconds=60)

    first = await client.get(f"/api/v1/trips/{first_id}", headers=headers)
    data = first.json()
    assert data["end_time"] == iso(t0)
    assert data["duration_seconds"] == 0
    assert data["end_position_id"] == data["start_position_id"]
    assert len(data["points"]) == 1
    events = data["events"]
    assert [event["event_type"] for event in events] == ["start", "end", "gps_gap"]
    assert events[1]["details"] == {"reason": "gps_gap"}
    gap = events[2]
    assert gap["position_id"] == str(p2.position_id)
    assert gap["details"]["gap_seconds"] == 60
    assert gap["details"]["previous_fix_time"] == iso(t0)
    assert gap["details"]["implied_speed_kmh"] == implied

    second = await client.get(f"/api/v1/trips/{second_id}", headers=headers)
    assert second.json()["distance_km"] == 0.0
    assert len(second.json()["points"]) == 1


async def test_unassign_closes_trip_and_unassigned_fixes_do_not_start_trips(
    client, platform_admin
):
    _, session = await _company(client, platform_admin, email="tripunassign@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_device(
        client,
        token,
        registration="KA01TR0007",
        imei="717777777777777",
        traccar_device_id=907,
    )
    await _assign(client, token, device["id"], vehicle["id"])
    t0 = NOW

    await _ingest(
        position_id=9701,
        traccar_device_id=907,
        fix_time=t0,
        latitude=12.9716,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    await _ingest(
        position_id=9702,
        traccar_device_id=907,
        fix_time=t0 + timedelta(seconds=60),
        latitude=12.9816,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    rows = await _trip_rows(vehicle["id"])
    assert len(rows) == 1
    trip_id = rows[0][0]
    assert rows[0][1] == "ongoing"

    unassign = await client.post(f"/api/v1/devices/{device['id']}/unassign", headers=headers)
    assert unassign.status_code == 204, unassign.text
    rows = await _trip_rows(vehicle["id"])
    assert len(rows) == 1
    assert rows[0][1] == "completed"
    assert rows[0][3] == t0 + timedelta(seconds=60)
    detail = await client.get(f"/api/v1/trips/{trip_id}", headers=headers)
    assert detail.status_code == 200, detail.text
    data = detail.json()
    distance = haversine_km(12.9716, 77.5946, 12.9816, 77.5946)
    assert data["status"] == "completed"
    assert data["distance_km"] == pytest.approx(round(distance, 3), abs=1e-3)
    assert data["duration_seconds"] == 60
    assert data["moving_seconds"] == 60
    assert data["stoppage_seconds"] == 0
    assert data["avg_speed_kmh"] == pytest.approx(
        round(round(distance, 3) / (60 / 3600.0), 2), abs=0.01
    )
    assert data["events"][-1]["event_type"] == "end"
    assert parse_dt(data["events"][-1]["occurred_at"]) == t0 + timedelta(seconds=60)
    assert data["events"][-1]["details"] == {"reason": "device_unassigned"}

    # A fix for the unassigned device is stored but starts no trip.
    unassigned_fix = await _ingest(
        position_id=9703,
        traccar_device_id=907,
        fix_time=t0 + timedelta(seconds=120),
        latitude=12.9916,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    assert unassigned_fix.current_updated is True
    rows = await _trip_rows(vehicle["id"])
    assert len(rows) == 1
    assert fetch_one("SELECT count(*) FROM trips") == (1,)
    assert fetch_one(
        "SELECT count(*) FROM trips WHERE status = 'ongoing'"
    ) == (0,)

    # Assigning the device again lets a newer moving fix start a new trip.
    await _assign(client, token, device["id"], vehicle["id"])
    await _ingest(
        position_id=9704,
        traccar_device_id=907,
        fix_time=t0 + timedelta(seconds=180),
        latitude=13.0016,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    rows = await _trip_rows(vehicle["id"])
    assert len(rows) == 2
    assert rows[1][1] == "ongoing"
    assert rows[1][2] == t0 + timedelta(seconds=180)


async def test_trip_start_rules(client, platform_admin):
    _, session = await _company(client, platform_admin, email="tripstart@co.in")
    token = session["access_token"]
    headers = bearer(token)
    cases = [
        ({"ignition": True, "speed_knots": 0.0, "motion": None}, True),
        ({"ignition": True, "speed_knots": None, "motion": None}, True),
        ({"ignition": None, "speed_knots": 2.0, "motion": None}, True),
        ({"ignition": None, "speed_knots": None, "motion": True}, True),
        ({"ignition": False, "speed_knots": 2.0, "motion": None}, True),
        ({"ignition": False, "speed_knots": 0.0, "motion": None}, False),
        ({"ignition": None, "speed_knots": 1.0, "motion": None}, False),
        ({"ignition": None, "speed_knots": None, "motion": False}, False),
    ]
    for index, (fix, should_start) in enumerate(cases):
        traccar_id = 920 + index
        vehicle, device = await _vehicle_device(
            client,
            token,
            registration=f"KA01TS{index:04d}",
            imei=f"72{index:013d}",
            traccar_device_id=traccar_id,
        )
        await _assign(client, token, device["id"], vehicle["id"])
        result = await _ingest(
            position_id=9800 + index,
            traccar_device_id=traccar_id,
            fix_time=NOW,
            latitude=12.9716,
            ignition=fix["ignition"],
            speed_knots=fix["speed_knots"],
            motion=fix["motion"],
        )
        rows = await _trip_rows(vehicle["id"])
        if should_start:
            assert len(rows) == 1, (index, fix, rows)
            assert rows[0][1] == "ongoing"
            detail = await client.get(f"/api/v1/trips/{rows[0][0]}", headers=headers)
            assert detail.status_code == 200
            data = detail.json()
            assert data["start_position_id"] == str(result.position_id)
            assert data["distance_km"] == 0.0
            assert len(data["points"]) == 1
            assert [event["event_type"] for event in data["events"]] == ["start"]
        else:
            assert rows == [], (index, fix, rows)


async def test_trip_list_detail_filters_pagination_alias_roles_and_archive(
    client, platform_admin
):
    company_a, session_a = await _company(
        client, platform_admin, email="tripesa@co.in", name="Trips A"
    )
    _, session_b = await _company(
        client, platform_admin, email="tripesb@co.in", name="Trips B"
    )
    token_a = session_a["access_token"]
    token_b = session_b["access_token"]
    headers_a = bearer(token_a)
    headers_b = bearer(token_b)

    vehicle_a1, device_a1 = await _vehicle_device(
        client,
        token_a,
        registration="KA01LA0001",
        imei="731111111111111",
        traccar_device_id=931,
    )
    vehicle_a2, device_a2 = await _vehicle_device(
        client,
        token_a,
        registration="KA01LA0002",
        imei="732222222222222",
        traccar_device_id=932,
        category="car",
    )
    vehicle_b1, device_b1 = await _vehicle_device(
        client,
        token_b,
        registration="KA01LB0001",
        imei="733333333333333",
        traccar_device_id=933,
    )
    await _assign(client, token_a, device_a1["id"], vehicle_a1["id"])
    await _assign(client, token_a, device_a2["id"], vehicle_a2["id"])
    await _assign(client, token_b, device_b1["id"], vehicle_b1["id"])

    # T1: vehicle A1, completed, starts at NOW.
    t1 = NOW
    await _ingest(
        position_id=9901,
        traccar_device_id=931,
        fix_time=t1,
        latitude=12.9716,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    await _ingest(
        position_id=9902,
        traccar_device_id=931,
        fix_time=t1 + timedelta(seconds=60),
        latitude=12.9816,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    last_t1 = await _ingest(
        position_id=9903,
        traccar_device_id=931,
        fix_time=t1 + timedelta(seconds=120),
        latitude=12.9816,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )

    # T2: vehicle A1, invalid, starts at NOW+3600.
    t2 = NOW + timedelta(seconds=3600)
    await _ingest(
        position_id=9904,
        traccar_device_id=931,
        fix_time=t2,
        latitude=12.9716,
        speed_knots=10.0,
        ignition=True,
    )
    await _ingest(
        position_id=9905,
        traccar_device_id=931,
        fix_time=t2 + timedelta(seconds=10),
        latitude=12.9717,
        speed_knots=0.0,
        ignition=False,
    )

    # T3: vehicle A2, completed, starts at NOW+1800.
    t3 = NOW + timedelta(seconds=1800)
    await _ingest(
        position_id=9906,
        traccar_device_id=932,
        fix_time=t3,
        latitude=13.0,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    await _ingest(
        position_id=9907,
        traccar_device_id=932,
        fix_time=t3 + timedelta(seconds=60),
        latitude=13.01,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    await _ingest(
        position_id=9908,
        traccar_device_id=932,
        fix_time=t3 + timedelta(seconds=120),
        latitude=13.01,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )

    # T4: company B, completed, starts at NOW+900.
    tb = NOW + timedelta(seconds=900)
    await _ingest(
        position_id=9909,
        traccar_device_id=933,
        fix_time=tb,
        latitude=14.0,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    await _ingest(
        position_id=9910,
        traccar_device_id=933,
        fix_time=tb + timedelta(seconds=60),
        latitude=14.01,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    await _ingest(
        position_id=9911,
        traccar_device_id=933,
        fix_time=tb + timedelta(seconds=120),
        latitude=14.01,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )

    rows = await _trip_rows(vehicle_a1["id"])
    assert len(rows) == 2
    trip1_id = str(rows[0][0])
    trip2_id = str(rows[1][0])
    rows_a2 = await _trip_rows(vehicle_a2["id"])
    assert len(rows_a2) == 1
    trip3_id = str(rows_a2[0][0])
    rows_b = await _trip_rows(vehicle_b1["id"])
    assert len(rows_b) == 1
    trip4_id = str(rows_b[0][0])

    listed = await _list_trips(client, headers_a)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert set(body) == PAGE_FIELDS
    assert body["total"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 25
    assert [row["id"] for row in body["items"]] == [trip2_id, trip3_id, trip1_id]
    assert all(set(row) == TRIP_FIELDS for row in body["items"])
    assert body["items"][0]["registration_number"] == "KA01LA0001"
    assert body["items"][1]["registration_number"] == "KA01LA0002"
    assert body["items"][0]["status"] == "invalid"
    assert body["items"][1]["status"] == "completed"
    assert body["items"][2]["status"] == "completed"
    assert parse_dt(body["items"][0]["start_time"]) == t2
    assert parse_dt(body["items"][1]["start_time"]) == t3
    assert parse_dt(body["items"][2]["start_time"]) == t1

    # Vehicle filter.
    by_vehicle = await _list_trips(client, headers_a, vehicle_id=vehicle_a1["id"])
    assert by_vehicle.status_code == 200
    assert by_vehicle.json()["total"] == 2
    assert [row["id"] for row in by_vehicle.json()["items"]] == [trip2_id, trip1_id]
    by_vehicle_2 = await _list_trips(client, headers_a, vehicle_id=vehicle_a2["id"])
    assert [row["id"] for row in by_vehicle_2.json()["items"]] == [trip3_id]

    # Status filter, case-insensitive.
    completed = await _list_trips(client, headers_a, status="completed")
    assert [row["id"] for row in completed.json()["items"]] == [trip3_id, trip1_id]
    assert completed.json()["total"] == 2
    completed_upper = await _list_trips(client, headers_a, status="COMPLETED")
    assert completed_upper.json() == completed.json()
    invalid = await _list_trips(client, headers_a, status="invalid")
    assert [row["id"] for row in invalid.json()["items"]] == [trip2_id]
    ongoing = await _list_trips(client, headers_a, status="ongoing")
    assert ongoing.json()["items"] == []
    assert ongoing.json()["total"] == 0
    combined = await _list_trips(
        client, headers_a, vehicle_id=vehicle_a1["id"], status="completed"
    )
    assert [row["id"] for row in combined.json()["items"]] == [trip1_id]
    bad_status = await _list_trips(client, headers_a, status="lost")
    assert bad_status.status_code == 400, bad_status.text
    assert bad_status.json()["error"]["code"] == "invalid_status"

    # Time range filters on start_time, inclusive.
    window = await _list_trips(
        client, headers_a, **{"from": iso(t3), "to": iso(t2)}
    )
    assert window.status_code == 200
    assert [row["id"] for row in window.json()["items"]] == [trip2_id, trip3_id]
    from_only = await _list_trips(client, headers_a, **{"from": iso(t3)})
    assert [row["id"] for row in from_only.json()["items"]] == [trip2_id, trip3_id]
    to_only = await _list_trips(client, headers_a, to=iso(t3))
    assert [row["id"] for row in to_only.json()["items"]] == [trip3_id, trip1_id]
    before_all = await _list_trips(
        client, headers_a, to=iso(NOW - timedelta(seconds=1))
    )
    assert before_all.json()["items"] == []
    assert before_all.json()["total"] == 0
    for bad_range in (
        {"from": iso(t1), "to": iso(t1)},
        {"from": iso(t2), "to": iso(t1)},
    ):
        error = await _list_trips(client, headers_a, **bad_range)
        assert error.status_code == 400, error.text
        assert error.json()["error"]["code"] == "invalid_time_range"

    # Lookup errors and tenant isolation.
    unknown_vehicle = await _list_trips(
        client, headers_a, vehicle_id=str(uuid.uuid4())
    )
    assert unknown_vehicle.status_code == 404
    assert unknown_vehicle.json()["error"]["code"] == "not_found"
    cross_vehicle = await _list_trips(
        client, headers_a, vehicle_id=vehicle_b1["id"]
    )
    assert cross_vehicle.status_code == 404
    other = await _list_trips(client, headers_b)
    assert other.status_code == 200
    assert [row["id"] for row in other.json()["items"]] == [trip4_id]
    assert other.json()["total"] == 1
    assert other.json()["items"][0]["registration_number"] == "KA01LB0001"

    # Pagination.
    page_1 = await _list_trips(client, headers_a, page_size=2, page=1)
    page_2 = await _list_trips(client, headers_a, page_size=2, page=2)
    page_3 = await _list_trips(client, headers_a, page_size=2, page=3)
    assert [row["id"] for row in page_1.json()["items"]] == [trip2_id, trip3_id]
    assert page_1.json()["total"] == 3
    assert page_1.json()["page_size"] == 2
    assert [row["id"] for row in page_2.json()["items"]] == [trip1_id]
    assert page_2.json()["total"] == 3
    assert page_3.json()["items"] == []
    assert page_3.json()["total"] == 3
    for bad_page in (
        {"page": 0},
        {"page_size": 0},
        {"page_size": 101},
    ):
        error = await _list_trips(client, headers_a, **bad_page)
        assert error.status_code == 422, bad_page

    # Detail.
    detail = await client.get(f"/api/v1/trips/{trip1_id}", headers=headers_a)
    assert detail.status_code == 200, detail.text
    data = detail.json()
    assert set(data) == TRIP_FIELDS | {"points", "events"}
    assert data["id"] == trip1_id
    assert data["vehicle_id"] == vehicle_a1["id"]
    assert data["end_position_id"] == str(last_t1.position_id)
    assert len(data["points"]) == 3
    assert all(set(point) == POINT_FIELDS for point in data["points"])
    assert len(data["events"]) == 2
    assert all(set(event) == EVENT_FIELDS for event in data["events"])
    cross_detail = await client.get(f"/api/v1/trips/{trip4_id}", headers=headers_a)
    assert cross_detail.status_code == 404
    assert cross_detail.json()["error"]["code"] == "not_found"
    own_b_detail = await client.get(f"/api/v1/trips/{trip4_id}", headers=headers_b)
    assert own_b_detail.status_code == 200
    missing_detail = await client.get(
        f"/api/v1/trips/{uuid.uuid4()}", headers=headers_a
    )
    assert missing_detail.status_code == 404
    bad_uuid = await client.get("/api/v1/trips/not-a-uuid", headers=headers_a)
    assert bad_uuid.status_code == 422

    # /tracking/trips is an alias of /trips for the list route.
    alias = await client.get(
        "/api/v1/tracking/trips",
        params={
            "vehicle_id": vehicle_a1["id"],
            "status": "completed",
            "from": iso(t1),
            "to": iso(t2),
            "page": 1,
            "page_size": 1,
        },
        headers=headers_a,
    )
    canonical = await _list_trips(
        client,
        headers_a,
        vehicle_id=vehicle_a1["id"],
        status="completed",
        page=1,
        page_size=1,
        **{"from": iso(t1), "to": iso(t2)},
    )
    assert alias.status_code == 200, alias.text
    assert alias.json() == canonical.json()
    alias_bad = await client.get(
        "/api/v1/tracking/trips", params={"status": "lost"}, headers=headers_a
    )
    assert alias_bad.status_code == 400
    assert alias_bad.json()["error"]["code"] == "invalid_status"
    alias_cross_vehicle = await client.get(
        "/api/v1/tracking/trips",
        params={"vehicle_id": vehicle_b1["id"]},
        headers=headers_a,
    )
    assert alias_cross_vehicle.status_code == 404

    # Every company role can read trips; platform admin and anonymous users cannot.
    for role in ("fleet_manager", "dispatcher", "viewer"):
        member = await _invite_and_login(
            client, token_a, email=f"{role}@trips.in", role=role
        )
        member_headers = bearer(member["access_token"])
        member_list = await _list_trips(client, member_headers)
        assert member_list.status_code == 200, role
        assert member_list.json()["total"] == 3
        member_detail = await client.get(
            f"/api/v1/trips/{trip1_id}", headers=member_headers
        )
        assert member_detail.status_code == 200, role
        member_alias = await client.get(
            "/api/v1/tracking/trips", headers=member_headers
        )
        assert member_alias.status_code == 200, role
    platform_list = await _list_trips(
        client, bearer(platform_admin["access_token"])
    )
    assert platform_list.status_code == 403
    assert platform_list.json()["error"]["code"] == "forbidden"
    platform_detail = await client.get(
        f"/api/v1/trips/{trip1_id}", headers=bearer(platform_admin["access_token"])
    )
    assert platform_detail.status_code == 403
    platform_alias = await client.get(
        "/api/v1/tracking/trips", headers=bearer(platform_admin["access_token"])
    )
    assert platform_alias.status_code == 403
    anonymous = await client.get("/api/v1/trips")
    assert anonymous.status_code == 401

    # Archived vehicles keep their trip history.
    unassign = await client.post(
        f"/api/v1/devices/{device_a1['id']}/unassign", headers=headers_a
    )
    assert unassign.status_code == 204, unassign.text
    archive = await client.delete(
        f"/api/v1/vehicles/{vehicle_a1['id']}", headers=headers_a
    )
    assert archive.status_code == 204, archive.text
    archived_list = await _list_trips(
        client, headers_a, vehicle_id=vehicle_a1["id"]
    )
    assert archived_list.status_code == 200, archived_list.text
    assert archived_list.json()["total"] == 2
    assert [row["id"] for row in archived_list.json()["items"]] == [trip2_id, trip1_id]
    archived_detail = await client.get(
        f"/api/v1/trips/{trip1_id}", headers=headers_a
    )
    assert archived_detail.status_code == 200, archived_detail.text
    assert archived_detail.json()["registration_number"] == "KA01LA0001"
    all_after_archive = await _list_trips(client, headers_a)
    assert all_after_archive.json()["total"] == 3


async def test_trip_tables_use_strict_tenant_rls(client, platform_admin):
    company_a, session_a = await _company(
        client, platform_admin, email="trip-rls-a@co.in", name="Trip RLS A"
    )
    company_b, session_b = await _company(
        client, platform_admin, email="trip-rls-b@co.in", name="Trip RLS B"
    )
    a_id = uuid.UUID(company_a["id"])
    b_id = uuid.UUID(company_b["id"])
    user_a_id = uuid.UUID(session_a["user"]["id"])
    token_a = session_a["access_token"]
    token_b = session_b["access_token"]
    headers_a = bearer(token_a)
    headers_b = bearer(token_b)

    vehicle_a, device_a = await _vehicle_device(
        client,
        token_a,
        registration="KA01RA0001",
        imei="741111111111111",
        traccar_device_id=941,
    )
    vehicle_b, device_b = await _vehicle_device(
        client,
        token_b,
        registration="KA01RB0001",
        imei="742222222222222",
        traccar_device_id=942,
    )
    await _assign(client, token_a, device_a["id"], vehicle_a["id"])
    await _assign(client, token_b, device_b["id"], vehicle_b["id"])

    await _ingest(
        position_id=9951,
        traccar_device_id=941,
        fix_time=NOW,
        latitude=12.9716,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    await _ingest(
        position_id=9952,
        traccar_device_id=942,
        fix_time=NOW,
        latitude=13.5,
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )

    row_a = fetch_one(
        "SELECT id FROM trips WHERE vehicle_id = %s", (uuid.UUID(vehicle_a["id"]),)
    )
    row_b = fetch_one(
        "SELECT id FROM trips WHERE vehicle_id = %s", (uuid.UUID(vehicle_b["id"]),)
    )
    assert row_a is not None and row_b is not None
    trip_a_id = row_a[0]
    trip_b_id = row_b[0]
    assert fetch_one("SELECT count(*) FROM trip_points") == (2,)
    assert fetch_one("SELECT count(*) FROM trip_events") == (2,)

    # No context: nothing is visible in any trip table.
    with app_connection() as conn:
        for table in ("trips", "trip_points", "trip_events"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table

    # Tenant A sees only its own trips, points and events; cross-tenant writes do nothing.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        trips = [row[0] for row in conn.execute("SELECT id FROM trips").fetchall()]
        assert trips == [trip_a_id]
        point_trips = {
            row[0] for row in conn.execute("SELECT trip_id FROM trip_points").fetchall()
        }
        assert point_trips == {trip_a_id}
        event_trips = {
            row[0] for row in conn.execute("SELECT trip_id FROM trip_events").fetchall()
        }
        assert event_trips == {trip_a_id}

        updated = conn.execute(
            "UPDATE trips SET status = 'completed' WHERE id = %s", (trip_b_id,)
        )
        assert updated.rowcount == 0
        updated_points = conn.execute(
            "UPDATE trip_points SET speed = 99 WHERE trip_id = %s", (trip_b_id,)
        )
        assert updated_points.rowcount == 0
        updated_events = conn.execute(
            "UPDATE trip_events SET details = '{}' WHERE trip_id = %s", (trip_b_id,)
        )
        assert updated_events.rowcount == 0

    # Cross-tenant inserts are blocked by RLS WITH CHECK.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO trips (tenant_id, vehicle_id, device_id, status, start_time) "
                "VALUES (%s, %s, %s, 'completed', now())",
                (b_id, uuid.UUID(vehicle_b["id"]), uuid.UUID(device_b["id"])),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO trip_points "
                "(tenant_id, trip_id, position_id, sequence, fix_time, latitude, longitude) "
                "VALUES (%s, %s, %s, 99, now(), 12.9, 77.5)",
                (b_id, trip_b_id, uuid.uuid4()),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO trip_events (tenant_id, trip_id, event_type, occurred_at) "
                "VALUES (%s, %s, 'start', now())",
                (b_id, trip_b_id),
            )

    # Composite tenant foreign keys block mixing tenant A's tenant_id with tenant B rows.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO trips (tenant_id, vehicle_id, device_id, status, start_time) "
                "VALUES (%s, %s, %s, 'completed', now())",
                (a_id, uuid.UUID(vehicle_b["id"]), uuid.UUID(device_a["id"])),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO trips (tenant_id, vehicle_id, device_id, status, start_time) "
                "VALUES (%s, %s, %s, 'completed', now())",
                (a_id, uuid.UUID(vehicle_a["id"]), uuid.UUID(device_b["id"])),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO trip_points "
                "(tenant_id, trip_id, position_id, sequence, fix_time, latitude, longitude) "
                "VALUES (%s, %s, %s, 98, now(), 12.9, 77.5)",
                (a_id, trip_b_id, uuid.uuid4()),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO trip_events (tenant_id, trip_id, event_type, occurred_at) "
                "VALUES (%s, %s, 'start', now())",
                (a_id, trip_b_id),
            )

    # API reads never cross tenants and the blocked writes changed nothing.
    list_a = await _list_trips(client, headers_a)
    list_b = await _list_trips(client, headers_b)
    assert [row["id"] for row in list_a.json()["items"]] == [str(trip_a_id)]
    assert [row["id"] for row in list_b.json()["items"]] == [str(trip_b_id)]
    assert (
        await client.get(f"/api/v1/trips/{trip_b_id}", headers=headers_a)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/trips/{trip_a_id}", headers=headers_b)
    ).status_code == 404
    assert fetch_one("SELECT status FROM trips WHERE id = %s", (trip_b_id,)) == ("ongoing",)
    assert fetch_one(
        "SELECT count(*) FROM trip_points WHERE trip_id = %s", (trip_b_id,)
    ) == (1,)
    assert fetch_one(
        "SELECT count(*) FROM trip_events WHERE trip_id = %s", (trip_b_id,)
    ) == (1,)

    # A vehicle has at most one ongoing trip (partial unique index).
    with psycopg.connect(owner_dsn()) as conn:
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute(
                "INSERT INTO trips (tenant_id, vehicle_id, device_id, status, start_time) "
                "VALUES (%s, %s, %s, 'ongoing', now())",
                (a_id, uuid.UUID(vehicle_a["id"]), uuid.UUID(device_a["id"])),
            )
        conn.rollback()
