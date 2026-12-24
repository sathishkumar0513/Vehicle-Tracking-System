"""Mocked Traccar HTTP tests: client, device registration, sync and mappers."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.integrations.traccar.traccar_client import (
    TraccarAuthError,
    TraccarConnectionError,
)
from app.integrations.traccar.traccar_devices import ensure_device, list_devices
from app.integrations.traccar.traccar_mappers import (
    InvalidPositionError,
    TraccarMappingError,
    map_traccar_device,
    map_traccar_position,
)
from app.integrations.traccar.traccar_positions import fetch_positions
from app.integrations.traccar.traccar_reports import fetch_trips
from tests.db_utils import fetch_all, fetch_one
from tests.helpers import bearer, create_company_with_admin, login_ok, register_device
from tests.traccar_fakes import (
    MockTraccar,
    device_json,
    request_json,
    session_ok,
    use_traccar,
)


async def _company_session(client, platform_admin, *, email: str = "fleet@traccar.in"):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Traccar Fleet Co", admin_email=email
    )
    session = await login_ok(client, email)
    return company, session


# ---------- Client unit tests (mock transport, real client) ----------


async def test_client_authenticates_and_sends_session_cookie():
    imei = "123456789012345"
    mock = MockTraccar()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/api/session":
            assert request.url.params["email"] == "api@traccar.local"
            assert request.url.params["password"] == "traccar-secret"
            return session_ok()
        if request.method == "POST" and request.url.path == "/api/devices":
            assert "JSESSIONID=test-session" in request.headers.get("cookie", "")
            assert request_json(request) == {
                "name": f"SAJO {imei}",
                "uniqueId": imei,
            }
            return httpx.Response(200, json=device_json(501, imei))
        return httpx.Response(404, text="not found")

    mock.handler = handler
    traccar = mock.client()
    device = await ensure_device(traccar, imei=imei, name=f"SAJO {imei}")
    assert device.id == 501
    assert device.unique_id == imei
    assert mock.calls() == ["POST /api/session", "POST /api/devices"]
    assert await traccar.websocket_cookie() == "JSESSIONID=test-session"


async def test_client_retries_transient_errors_with_exponential_backoff():
    imei = "123456789012345"
    mock = MockTraccar()
    failures = {"count": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/session":
            return session_ok()
        failures["count"] += 1
        if failures["count"] <= 2:
            return httpx.Response(503, text="temporarily unavailable")
        return httpx.Response(200, json=[device_json(7, imei)])

    mock.handler = handler
    traccar = mock.client(max_retries=2, backoff_base=0.5)
    devices = await list_devices(traccar)
    assert [device.id for device in devices] == [7]
    assert mock.sleeps == [0.5, 1.0]
    assert mock.calls().count("GET /api/devices") == 3


async def test_client_retries_once_after_unauthorized():
    imei = "123456789012345"
    mock = MockTraccar()
    state = {"sessions": 0, "devices": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/session":
            state["sessions"] += 1
            return session_ok(cookie=f"JSESSIONID=session{state['sessions']}")
        state["devices"] += 1
        if state["devices"] == 1:
            return httpx.Response(401, text="session expired")
        return httpx.Response(200, json=[device_json(9, imei)])

    mock.handler = handler
    # Re-login must not need a retry budget.
    traccar = mock.client(max_retries=0)
    devices = await list_devices(traccar)
    assert [device.id for device in devices] == [9]
    assert state == {"sessions": 2, "devices": 2}

    # Repeated 401 after re-login raises an auth error and does not loop.
    mock2 = MockTraccar()
    sessions = {"count": 0}

    def always_unauthorized(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/session":
            sessions["count"] += 1
            return session_ok(cookie=f"JSESSIONID=s{sessions['count']}")
        return httpx.Response(401, text="still unauthorized")

    mock2.handler = always_unauthorized
    traccar2 = mock2.client(max_retries=1)
    with pytest.raises(TraccarAuthError):
        await list_devices(traccar2)
    assert mock2.calls() == [
        "POST /api/session",
        "GET /api/devices",
        "POST /api/session",
        "GET /api/devices",
    ]


async def test_client_maps_auth_and_connection_errors_without_leaking_secrets():
    mock = MockTraccar()
    mock.handler = lambda request: httpx.Response(401, text="bad credentials")
    traccar = mock.client()
    with pytest.raises(TraccarAuthError) as auth_error:
        await list_devices(traccar)
    assert "traccar-secret" not in str(auth_error.value)
    assert "api@traccar.local" not in str(auth_error.value)

    mock2 = MockTraccar()

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    mock2.handler = refuse
    traccar2 = mock2.client(max_retries=1, backoff_base=0.1)
    with pytest.raises(TraccarConnectionError):
        await list_devices(traccar2)
    assert mock2.sleeps == [0.1]


async def test_fetch_positions_and_trips_build_expected_queries():
    mock = MockTraccar()
    frm = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)
    to = datetime(2026, 12, 24, 11, 0, tzinfo=timezone.utc)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/session":
            return session_ok()
        if request.url.path == "/api/positions":
            return httpx.Response(200, json=[{"id": 1}])
        if request.url.path == "/api/reports/trips":
            return httpx.Response(200, json=[])
        return httpx.Response(404, text="not found")

    mock.handler = handler
    traccar = mock.client()
    positions = await fetch_positions(traccar, device_id=5, from_time=frm, to_time=to)
    assert positions == [{"id": 1}]
    position_request = next(r for r in mock.requests if r.url.path == "/api/positions")
    assert position_request.url.params["deviceId"] == "5"
    assert position_request.url.params["from"] == frm.isoformat()
    assert position_request.url.params["to"] == to.isoformat()

    trips = await fetch_trips(traccar, device_id=5, from_time=frm, to_time=to)
    assert trips == []
    trips_request = next(r for r in mock.requests if r.url.path == "/api/reports/trips")
    assert trips_request.url.params["deviceId"] == "5"
    assert trips_request.url.params["from"] == frm.isoformat()


# ---------- Pure mapper tests ----------


def test_mapper_converts_units_and_keeps_missing_telemetry_null():
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    mapped = map_traccar_position(
        {
            "id": 10,
            "deviceId": 501,
            "fixTime": "2026-12-24T11:59:00Z",
            "latitude": 12.9716,
            "longitude": 77.5946,
            "speed": 10.0,
            "course": 90.0,
            "altitude": 920.5,
            "accuracy": 5.0,
            "attributes": {
                "ignition": True,
                "motion": True,
                "batteryVoltage": 12.6,
                "power": True,
            },
        },
        now=now,
    )
    assert mapped.traccar_position_id == 10
    assert mapped.traccar_device_id == 501
    assert mapped.fix_time == datetime(2026, 12, 24, 11, 59, tzinfo=timezone.utc)
    assert mapped.latitude == 12.9716
    assert mapped.longitude == 77.5946
    assert mapped.speed_kmh == 18.52
    assert mapped.course == 90.0
    assert mapped.altitude == 920.5
    assert mapped.accuracy == 5.0
    assert mapped.ignition is True
    assert mapped.motion is True
    assert mapped.battery_voltage == 12.6
    assert mapped.external_power is True

    bare = map_traccar_position(
        {
            "id": 11,
            "deviceId": 501,
            "fixTime": "2026-12-24T11:58:00Z",
            "latitude": 12.97,
            "longitude": 77.59,
            "attributes": {},
        },
        now=now,
    )
    assert bare.speed_kmh is None
    assert bare.course is None
    assert bare.altitude is None
    assert bare.accuracy is None
    assert bare.ignition is None
    assert bare.motion is None
    assert bare.battery_voltage is None
    assert bare.external_power is None

    untrusted = map_traccar_position(
        {
            "id": 12,
            "deviceId": 501,
            "fixTime": "2026-12-24T11:57:00Z",
            "latitude": 12.97,
            "longitude": 77.59,
            "speed": -5,
            "course": 360.0,
            "accuracy": -1,
            "attributes": {
                "ignition": 1,
                "motion": "true",
                "batteryVoltage": -1,
                "power": "on",
            },
        },
        now=now,
    )
    assert untrusted.speed_kmh is None
    assert untrusted.course is None
    assert untrusted.accuracy is None
    assert untrusted.ignition is None
    assert untrusted.motion is None
    assert untrusted.battery_voltage is None
    assert untrusted.external_power is None

    imei_mapped = map_traccar_position(
        {
            "id": 13,
            "deviceId": 501,
            "uniqueId": "123456789012345",
            "fixTime": "2026-12-24T11:57:00Z",
            "latitude": 12.97,
            "longitude": 77.59,
        },
        now=now,
    )
    assert imei_mapped.imei == "123456789012345"

    # Raw attributes keep bounded scalars only.
    cleaned = map_traccar_position(
        {
            "id": 14,
            "deviceId": 501,
            "fixTime": "2026-12-24T11:56:00Z",
            "latitude": 12.97,
            "longitude": 77.59,
            "attributes": {
                "ignition": True,
                "satellites": 7,
                "missing": None,
                "nested": {"a": 1},
                "items": [1, 2],
                "long": "x" * 300,
            },
        },
        now=now,
    )
    assert cleaned.attributes == {
        "ignition": True,
        "satellites": 7,
        "missing": None,
        "long": "x" * 200,
    }


def test_mapper_rejects_invalid_positions_and_devices():
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    base = {
        "id": 20,
        "deviceId": 501,
        "fixTime": "2026-12-24T11:59:00Z",
        "latitude": 12.97,
        "longitude": 77.59,
    }
    bad_positions = [
        {**base, "latitude": 90.5},
        {**base, "latitude": -90.5},
        {**base, "longitude": 180.5},
        {**base, "latitude": "12.97"},
        {**base, "fixTime": "not-a-date"},
        {k: v for k, v in base.items() if k != "fixTime"},
        {**base, "fixTime": (now + timedelta(minutes=10)).isoformat()},
        {k: v for k, v in base.items() if k != "id"},
        {**base, "id": True},
        "not-an-object",
    ]
    for payload in bad_positions:
        with pytest.raises(InvalidPositionError):
            map_traccar_position(payload, now=now)

    with pytest.raises(TraccarMappingError):
        map_traccar_device({"uniqueId": "123456789012345"})
    with pytest.raises(TraccarMappingError):
        map_traccar_device({"id": 5, "uniqueId": ""})
    with pytest.raises(TraccarMappingError):
        map_traccar_device("bad")

    device = map_traccar_device(device_json(44, "123456789012345"))
    assert device.id == 44
    assert device.unique_id == "123456789012345"
    assert device.last_update == datetime(2026, 12, 24, 11, 59, tzinfo=timezone.utc)


# ---------- Device registration and sync API tests ----------


async def test_register_device_creates_traccar_device_and_stores_mapping(
    client, platform_admin
):
    _, session = await _company_session(client, platform_admin)
    imei = "123456789012345"
    mock = MockTraccar()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/session":
            return session_ok()
        if request.method == "POST" and request.url.path == "/api/devices":
            assert request_json(request) == {"name": f"SAJO {imei}", "uniqueId": imei}
            return httpx.Response(200, json=device_json(501, imei))
        return httpx.Response(404, text="not found")

    mock.handler = handler
    use_traccar(mock.client())

    created = await client.post(
        "/api/v1/devices",
        json={"imei": imei, "protocol": "gt06"},
        headers=bearer(session["access_token"]),
    )
    assert created.status_code == 201, created.text
    device = created.json()
    assert device["traccar_registered"] is True
    assert fetch_one(
        "SELECT traccar_device_id FROM gps_devices WHERE id = %s",
        (uuid.UUID(device["id"]),),
    ) == (501,)
    assert mock.calls() == ["POST /api/session", "POST /api/devices"]
    actions = [
        row[0]
        for row in fetch_all(
            "SELECT action FROM audit_logs WHERE resource_type = 'device' ORDER BY created_at"
        )
    ]
    assert actions == ["device.create"]

    detail = await client.get(
        f"/api/v1/devices/{device['id']}", headers=bearer(session["access_token"])
    )
    assert detail.json()["traccar_registered"] is True


async def test_register_device_traccar_failures_store_no_local_device(client, platform_admin):
    _, session = await _company_session(client, platform_admin, email="fail@traccar.in")
    headers = bearer(session["access_token"])
    imei = "223456789012345"

    mock = MockTraccar()

    def failing(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/session":
            return session_ok()
        return httpx.Response(500, text="traccar exploded")

    mock.handler = failing
    use_traccar(mock.client(max_retries=1, backoff_base=0.25))
    response = await client.post(
        "/api/v1/devices", json={"imei": imei, "protocol": "gt06"}, headers=headers
    )
    assert response.status_code == 502, response.text
    assert response.json()["error"]["code"] == "traccar_error"
    assert mock.sleeps == [0.25]
    assert fetch_one("SELECT count(*) FROM gps_devices") == (0,)
    listed = await client.get("/api/v1/devices", headers=headers)
    assert listed.json()["total"] == 0
    assert listed.json()["items"] == []

    mock_auth = MockTraccar()
    mock_auth.handler = lambda request: httpx.Response(401, text="bad credentials")
    use_traccar(mock_auth.client())
    response = await client.post(
        "/api/v1/devices", json={"imei": imei, "protocol": "gt06"}, headers=headers
    )
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "traccar_error"
    assert "traccar-secret" not in response.text
    assert fetch_one("SELECT count(*) FROM gps_devices") == (0,)


async def test_register_device_links_existing_traccar_device_on_conflict(client, platform_admin):
    _, session = await _company_session(client, platform_admin, email="conflict@traccar.in")
    imei = "323456789012345"
    mock = MockTraccar()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/session":
            return session_ok()
        if request.method == "POST" and request.url.path == "/api/devices":
            return httpx.Response(400, text="Device with unique identifier already exists")
        if request.method == "GET" and request.url.path == "/api/devices":
            return httpx.Response(
                200, json=[device_json(777, imei), device_json(778, "999999999999999")]
            )
        return httpx.Response(404, text="not found")

    mock.handler = handler
    use_traccar(mock.client())
    created = await client.post(
        "/api/v1/devices",
        json={"imei": imei, "protocol": "gt06"},
        headers=bearer(session["access_token"]),
    )
    assert created.status_code == 201, created.text
    device = created.json()
    assert device["traccar_registered"] is True
    assert fetch_one(
        "SELECT traccar_device_id FROM gps_devices WHERE id = %s",
        (uuid.UUID(device["id"]),),
    ) == (777,)
    assert mock.calls() == ["POST /api/session", "POST /api/devices", "GET /api/devices"]


async def test_sync_endpoint_links_local_device_and_is_idempotent(client, platform_admin):
    _, session = await _company_session(client, platform_admin, email="sync@traccar.in")
    token = session["access_token"]
    headers = bearer(token)

    use_traccar(None)
    device = await register_device(client, token, imei="423456789012345")
    second_device = await register_device(client, token, imei="523456789012345")
    assert device["traccar_registered"] is False
    assert second_device["traccar_registered"] is False

    mock = MockTraccar()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/session":
            return session_ok()
        if request.method == "POST" and request.url.path == "/api/devices":
            body = request_json(request)
            return httpx.Response(200, json=device_json(888, body["uniqueId"]))
        return httpx.Response(404, text="not found")

    mock.handler = handler
    use_traccar(mock.client())

    first = await client.post(f"/api/v1/devices/{device['id']}/sync", headers=headers)
    assert first.status_code == 200, first.text
    assert first.json()["traccar_registered"] is True
    assert fetch_one(
        "SELECT traccar_device_id FROM gps_devices WHERE id = %s",
        (uuid.UUID(device["id"]),),
    ) == (888,)
    assert mock.calls().count("POST /api/devices") == 1

    second = await client.post(f"/api/v1/devices/{device['id']}/sync", headers=headers)
    assert second.status_code == 200
    assert second.json()["traccar_registered"] is True
    assert mock.calls().count("POST /api/devices") == 1
    assert fetch_one("SELECT count(*) FROM audit_logs WHERE action = 'device.traccar_sync'") == (1,)

    invite = await client.post(
        "/api/v1/users/invite",
        json={
            "email": "manager@traccar.in",
            "role": "fleet_manager",
            "full_name": "Fleet Manager",
            "password": "MemberPass123!",
        },
        headers=headers,
    )
    assert invite.status_code == 201, invite.text
    manager = await login_ok(client, "manager@traccar.in", "MemberPass123!")
    denied = await client.post(
        f"/api/v1/devices/{device['id']}/sync",
        headers=bearer(manager["access_token"]),
    )
    assert denied.status_code == 403

    missing = await client.post(
        "/api/v1/devices/00000000-0000-0000-0000-000000000000/sync", headers=headers
    )
    assert missing.status_code == 404

    use_traccar(None)
    disabled = await client.post(
        f"/api/v1/devices/{second_device['id']}/sync", headers=headers
    )
    assert disabled.status_code == 503
    assert disabled.json()["error"]["code"] == "traccar_disabled"


async def test_sync_failure_keeps_device_unlinked(client, platform_admin):
    _, session = await _company_session(client, platform_admin, email="syncfail@traccar.in")
    token = session["access_token"]
    headers = bearer(token)
    use_traccar(None)
    device = await register_device(client, token, imei="623456789012345")

    mock = MockTraccar()
    mock.handler = lambda request: httpx.Response(503, text="traccar down")
    use_traccar(mock.client(max_retries=0))
    response = await client.post(f"/api/v1/devices/{device['id']}/sync", headers=headers)
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "traccar_error"
    assert fetch_one(
        "SELECT traccar_device_id FROM gps_devices WHERE id = %s",
        (uuid.UUID(device["id"]),),
    ) == (None,)
    assert fetch_one("SELECT count(*) FROM audit_logs WHERE action = 'device.traccar_sync'") == (0,)
