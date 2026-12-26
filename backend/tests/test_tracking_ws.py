"""Live tracking WebSocket tests: protocol handler, auth, revalidation, limits and real DB."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import psycopg
import pytest
from starlette.websockets import WebSocketDisconnect

from app.api import tracking_ws as tracking_ws_module
from app.api.tracking_ws import (
    MAX_CLIENT_MESSAGES_PER_SECOND,
    MAX_MESSAGE_CHARS,
    TrackingSocket,
)
from app.core.config import get_settings
from app.services.alert_evaluation import evaluate_offline_alerts
from app.services.ingestion_service import ingest_traccar_position
from app.services.principal_service import Principal
from app.services.tracking_live_service import AlertEvent, TrackingSocketAuthError
from tests.db_utils import owner_dsn
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok, register_device

NOW = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)


class FakeWebSocket:
    """Minimal async WebSocket double with the methods used by TrackingSocket."""

    def __init__(self) -> None:
        self.incoming: asyncio.Queue[str | None] = asyncio.Queue()
        self.sent: list[dict[str, Any]] = []
        self.accepted = False
        self.close_code: int | None = None
        self.close_reason: str | None = None
        self.closed = asyncio.Event()

    async def accept(self) -> None:
        self.accepted = True

    async def receive_text(self) -> str:
        item = await self.incoming.get()
        if item is None:
            raise WebSocketDisconnect(1000)
        return item

    async def send_json(self, payload: dict[str, Any]) -> None:
        if self.close_code is not None:
            raise RuntimeError("socket is closed")
        self.sent.append(payload)

    async def close(self, code: int = 1000, reason: str = "") -> None:
        if self.close_code is None:
            self.close_code = code
            self.close_reason = reason
        self.closed.set()

    def push(self, payload: Any) -> None:
        self.incoming.put_nowait(payload if isinstance(payload, str) else json.dumps(payload))

    def disconnect(self) -> None:
        self.incoming.put_nowait(None)

    async def wait_for_sent(self, count: int, timeout: float = 2.0) -> list[dict[str, Any]]:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while len(self.sent) < count:
            if loop.time() >= deadline:
                raise AssertionError(f"Expected {count} messages, got {self.sent}")
            await asyncio.sleep(0.005)
        return list(self.sent)

    async def wait_closed(self, timeout: float = 2.0) -> int:
        await asyncio.wait_for(self.closed.wait(), timeout=timeout)
        assert self.close_code is not None
        return self.close_code


def make_principal(**overrides: Any) -> Principal:
    values: dict[str, Any] = {
        "user_id": uuid.uuid4(),
        "email": "live@co.in",
        "full_name": "Live User",
        "tenant_id": uuid.uuid4(),
        "membership_id": uuid.uuid4(),
        "role": "dispatcher",
        "is_platform_admin": False,
        "permissions": frozenset({"tracking.read"}),
        "token_expires_at": datetime.now(timezone.utc) + timedelta(minutes=5),
    }
    values.update(overrides)
    return Principal(**values)


def position_message(
    vehicle_id: uuid.UUID,
    *,
    latitude: float = 12.97,
    fix_time: str = "2026-12-24T11:59:00Z",
    speed_kmh: float = 18.52,
    status: str = "moving",
) -> dict[str, Any]:
    return {
        "type": "position",
        "vehicle_id": str(vehicle_id),
        "fix_time": fix_time,
        "latitude": latitude,
        "longitude": 77.59,
        "speed_kmh": speed_kmh,
        "course": 90.0,
        "ignition": True,
        "status": status,
    }


async def _no_vehicles(_principal: Principal, _ids: set[uuid.UUID]) -> set[uuid.UUID]:
    return set()


async def _no_states(
    _principal: Principal, _ids: set[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    return {}


async def test_socket_authenticates_subscribes_filters_and_pushes_changes():
    ws = FakeWebSocket()
    principal = make_principal()
    vehicle_a = uuid.uuid4()
    vehicle_other = uuid.uuid4()
    allowed = {vehicle_a}
    state_map: dict[uuid.UUID, dict[str, Any]] = {
        vehicle_a: position_message(vehicle_a),
        vehicle_other: position_message(vehicle_other),
    }
    auth_calls: list[tuple[str, uuid.UUID | None]] = []

    async def fake_auth(token: str, company_id: uuid.UUID | None) -> Principal:
        auth_calls.append((token, company_id))
        return principal

    async def fake_vehicles(
        _principal: Principal, requested: set[uuid.UUID]
    ) -> set[uuid.UUID]:
        return requested & allowed

    async def fake_states(
        _principal: Principal, ids: set[uuid.UUID]
    ) -> dict[uuid.UUID, dict[str, Any]]:
        return {vid: msg for vid, msg in state_map.items() if vid in ids}

    ws.push({"type": "auth", "token": " good-token ", "company_id": str(principal.tenant_id)})
    ws.push(
        {
            "type": "subscribe",
            "vehicle_ids": [str(vehicle_a), str(vehicle_other), "not-a-uuid", 42],
        }
    )
    handler = TrackingSocket(
        ws,
        auth=fake_auth,
        vehicles=fake_vehicles,
        states=fake_states,
        auth_timeout=0.5,
        poll_interval=0.02,
        revalidate_interval=10.0,
    )
    task = asyncio.create_task(handler.run())

    await ws.wait_for_sent(1)
    await asyncio.sleep(0.08)
    assert len(ws.sent) == 1
    message = ws.sent[0]
    assert set(message) == {
        "type",
        "vehicle_id",
        "fix_time",
        "latitude",
        "longitude",
        "speed_kmh",
        "course",
        "ignition",
        "status",
    }
    assert message == position_message(vehicle_a)
    assert auth_calls == [("good-token", principal.tenant_id)]

    state_map[vehicle_a] = position_message(
        vehicle_a,
        latitude=12.99,
        fix_time="2026-12-24T11:59:30Z",
        speed_kmh=0.0,
        status="stopped",
    )
    await ws.wait_for_sent(2)
    assert ws.sent[1] == state_map[vehicle_a]
    assert all(row["vehicle_id"] != str(vehicle_other) for row in ws.sent)

    ws.push({"type": "ping"})
    await ws.wait_for_sent(3)
    assert ws.sent[2] == {"type": "pong"}

    # Re-subscribing to nothing clears the subscription and stops updates.
    ws.push({"type": "subscribe", "vehicle_ids": []})
    await asyncio.sleep(0.06)
    state_map[vehicle_a] = position_message(vehicle_a, latitude=13.5)
    await asyncio.sleep(0.08)
    assert len(ws.sent) == 3

    ws.disconnect()
    await asyncio.wait_for(task, timeout=1.0)
    assert ws.accepted is True


async def test_socket_ignores_invalid_and_unknown_messages():
    ws = FakeWebSocket()
    principal = make_principal()

    async def fake_auth(token: str, company_id: uuid.UUID | None) -> Principal:
        return principal

    ws.push({"type": "auth", "token": "good-token"})
    ws.push("not-json")
    ws.push({"type": "unknown"})
    ws.push(["not", "an", "object"])
    ws.push({"type": "subscribe", "vehicle_ids": "not-a-list"})
    ws.push({"type": "auth", "token": "again"})
    ws.push({"type": "ping"})
    handler = TrackingSocket(
        ws,
        auth=fake_auth,
        vehicles=_no_vehicles,
        states=_no_states,
        auth_timeout=0.5,
        poll_interval=0.02,
        revalidate_interval=10.0,
    )
    task = asyncio.create_task(handler.run())
    await ws.wait_for_sent(1)
    await asyncio.sleep(0.05)
    assert ws.sent == [{"type": "pong"}]
    assert ws.close_code is None
    ws.disconnect()
    await asyncio.wait_for(task, timeout=1.0)


@pytest.mark.parametrize(
    ("messages", "expected_code", "auth_expected"),
    [
        ([], 4401, 0),
        ([{"type": "ping"}], 4401, 0),
        ([{"type": "auth"}], 4401, 0),
        ([{"type": "auth", "token": "   "}], 4401, 0),
        ([{"type": "auth", "token": "good", "company_id": "not-a-uuid"}], 4401, 0),
        ([{"type": "auth", "token": "expired"}], 4401, 1),
        ([{"type": "auth", "token": "no-perm"}], 4403, 1),
        ([{"type": "auth", "token": "bad-company"}], 4403, 1),
    ],
)
async def test_socket_auth_failures_close_with_expected_code(
    messages, expected_code, auth_expected
):
    ws = FakeWebSocket()
    principal = make_principal()
    auth_calls = {"count": 0}

    async def fake_auth(token: str, company_id: uuid.UUID | None) -> Principal:
        auth_calls["count"] += 1
        if token == "good":
            return principal
        if token == "expired":
            raise TrackingSocketAuthError(4401, "Access token is invalid or expired.")
        if token == "no-perm":
            raise TrackingSocketAuthError(4403, "You do not have permission to view tracking.")
        if token == "bad-company":
            raise TrackingSocketAuthError(
                4403, "The selected company does not match this access token."
            )
        raise AssertionError(token)

    for message in messages:
        ws.push(message)
    handler = TrackingSocket(
        ws,
        auth=fake_auth,
        vehicles=_no_vehicles,
        states=_no_states,
        auth_timeout=0.05,
        poll_interval=0.02,
        revalidate_interval=10.0,
    )
    task = asyncio.create_task(handler.run())
    assert await ws.wait_closed() == expected_code
    await asyncio.wait_for(task, timeout=1.0)
    assert ws.accepted is True
    assert auth_calls["count"] == auth_expected


async def test_socket_closes_when_token_expires():
    ws = FakeWebSocket()
    clock_now = [datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)]
    principal = make_principal(token_expires_at=clock_now[0] + timedelta(seconds=10))

    async def fake_auth(token: str, company_id: uuid.UUID | None) -> Principal:
        return principal

    ws.push({"type": "auth", "token": "t"})
    handler = TrackingSocket(
        ws,
        auth=fake_auth,
        vehicles=_no_vehicles,
        states=_no_states,
        auth_timeout=0.5,
        poll_interval=0.01,
        revalidate_interval=100.0,
        clock=lambda: clock_now[0],
    )
    task = asyncio.create_task(handler.run())
    await asyncio.sleep(0.04)
    assert ws.close_code is None
    clock_now[0] += timedelta(seconds=11)
    assert await ws.wait_closed() == 4401
    await asyncio.wait_for(task, timeout=1.0)


async def test_socket_revalidates_and_closes_when_permission_is_removed():
    ws = FakeWebSocket()
    clock_now = [datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)]
    principal = make_principal(token_expires_at=clock_now[0] + timedelta(minutes=5))
    calls = {"count": 0}

    async def fake_auth(token: str, company_id: uuid.UUID | None) -> Principal:
        calls["count"] += 1
        if calls["count"] == 1:
            return principal
        raise TrackingSocketAuthError(4403, "You do not have permission to view tracking.")

    ws.push({"type": "auth", "token": "t"})
    handler = TrackingSocket(
        ws,
        auth=fake_auth,
        vehicles=_no_vehicles,
        states=_no_states,
        auth_timeout=0.5,
        poll_interval=0.01,
        revalidate_interval=30.0,
        clock=lambda: clock_now[0],
    )
    task = asyncio.create_task(handler.run())
    await asyncio.sleep(0.04)
    assert calls["count"] == 1
    clock_now[0] += timedelta(seconds=31)
    assert await ws.wait_closed() == 4403
    assert calls["count"] == 2
    await asyncio.wait_for(task, timeout=1.0)


async def test_socket_limits_message_size_and_rate():
    clock_fixed = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    principal = make_principal(token_expires_at=clock_fixed + timedelta(minutes=5))

    async def fake_auth(token: str, company_id: uuid.UUID | None) -> Principal:
        return principal

    # Oversized message after auth closes with 1009.
    ws = FakeWebSocket()
    ws.push({"type": "auth", "token": "t"})
    ws.push("x" * (MAX_MESSAGE_CHARS + 1))
    handler = TrackingSocket(
        ws,
        auth=fake_auth,
        vehicles=_no_vehicles,
        states=_no_states,
        auth_timeout=0.5,
        poll_interval=0.01,
        revalidate_interval=10.0,
        clock=lambda: clock_fixed,
    )
    task = asyncio.create_task(handler.run())
    assert await ws.wait_closed() == 1009
    await asyncio.wait_for(task, timeout=1.0)

    # Oversized auth message also closes with 1009.
    ws_auth = FakeWebSocket()
    ws_auth.push("x" * (MAX_MESSAGE_CHARS + 1))
    handler_auth = TrackingSocket(
        ws_auth,
        auth=fake_auth,
        vehicles=_no_vehicles,
        states=_no_states,
        auth_timeout=0.5,
        poll_interval=0.01,
        revalidate_interval=10.0,
        clock=lambda: clock_fixed,
    )
    task_auth = asyncio.create_task(handler_auth.run())
    assert await ws_auth.wait_closed() == 1009
    await asyncio.wait_for(task_auth, timeout=1.0)

    # More than 30 client messages in one second closes with 1008.
    ws_rate = FakeWebSocket()
    ws_rate.push({"type": "auth", "token": "t"})
    for _ in range(MAX_CLIENT_MESSAGES_PER_SECOND + 5):
        ws_rate.push({"type": "ping"})
    handler_rate = TrackingSocket(
        ws_rate,
        auth=fake_auth,
        vehicles=_no_vehicles,
        states=_no_states,
        auth_timeout=0.5,
        poll_interval=0.01,
        revalidate_interval=10.0,
        clock=lambda: clock_fixed,
    )
    task_rate = asyncio.create_task(handler_rate.run())
    assert await ws_rate.wait_closed() == 1008
    assert len(ws_rate.sent) == MAX_CLIENT_MESSAGES_PER_SECOND
    assert all(message == {"type": "pong"} for message in ws_rate.sent)
    await asyncio.wait_for(task_rate, timeout=1.0)


def test_websocket_route_is_registered_on_app():
    from app.main import app

    assert app.url_path_for("tracking_websocket") == "/ws/tracking"


# ---------- Real database endpoint test (fake socket wrapper, real auth and RLS) ----------


async def _company_setup(
    client,
    platform_admin,
    *,
    email: str,
    name: str,
    registration: str,
    imei: str,
    traccar_device_id: int,
):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name=name, admin_email=email
    )
    session = await login_ok(client, email)
    token = session["access_token"]
    vehicle = await create_vehicle(client, token, registration_number=registration)
    device = await register_device(client, token, imei=imei)
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE gps_devices SET traccar_device_id = %s WHERE id = %s",
            (traccar_device_id, uuid.UUID(device["id"])),
        )
    assigned = await client.post(
        f"/api/v1/devices/{device['id']}/assign",
        json={"vehicle_id": vehicle["id"]},
        headers=bearer(token),
    )
    assert assigned.status_code == 200, assigned.text
    return company, session, vehicle, device


def _ingest_payload(
    position_id: int,
    traccar_device_id: int,
    *,
    latitude: float,
    fix_time: datetime,
    speed: float = 10.0,
):
    return {
        "id": position_id,
        "deviceId": traccar_device_id,
        "fixTime": fix_time.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "latitude": latitude,
        "longitude": 77.5,
        "speed": speed,
        "course": 90.0,
        "attributes": {"ignition": True, "motion": True},
    }


async def test_websocket_endpoint_real_db_tenant_filtering_and_live_update(
    client, platform_admin, monkeypatch
):
    fast_settings = get_settings().model_copy(
        update={
            "tracking_ws_auth_timeout_seconds": 0.5,
            "tracking_ws_poll_seconds": 0.03,
            "tracking_ws_revalidate_seconds": 5.0,
        }
    )
    monkeypatch.setattr(tracking_ws_module, "get_settings", lambda: fast_settings)

    company_a, session_a, vehicle_a, device_a = await _company_setup(
        client,
        platform_admin,
        email="wsa@co.in",
        name="WS A",
        registration="KA01WA0001",
        imei="981111111111111",
        traccar_device_id=901,
    )
    _company_b, session_b, vehicle_b, device_b = await _company_setup(
        client,
        platform_admin,
        email="wsb@co.in",
        name="WS B",
        registration="KA01WB0001",
        imei="982222222222222",
        traccar_device_id=902,
    )
    res_a = await ingest_traccar_position(
        _ingest_payload(9101, 901, latitude=12.1, fix_time=NOW - timedelta(seconds=20)), now=NOW
    )
    res_b = await ingest_traccar_position(
        _ingest_payload(9102, 902, latitude=13.2, fix_time=NOW - timedelta(seconds=10)), now=NOW
    )
    assert res_a.status == "ingested"
    assert res_b.status == "ingested"

    ws = FakeWebSocket()
    ws.push(
        {
            "type": "auth",
            "token": session_a["access_token"],
            "company_id": company_a["id"],
        }
    )
    ws.push(
        {
            "type": "subscribe",
            "vehicle_ids": [vehicle_a["id"], vehicle_b["id"], str(uuid.uuid4())],
        }
    )
    task = asyncio.create_task(tracking_ws_module.tracking_websocket(ws))
    await ws.wait_for_sent(1)
    await asyncio.sleep(0.1)
    assert len(ws.sent) == 1
    snapshot = ws.sent[0]
    assert snapshot["type"] == "position"
    assert snapshot["vehicle_id"] == vehicle_a["id"]
    assert snapshot["latitude"] == 12.1
    assert snapshot["speed_kmh"] == 18.52
    assert snapshot["status"] == "moving"
    assert all(row["vehicle_id"] != vehicle_b["id"] for row in ws.sent)

    # Simulate the Traccar consumer storing newer current positions for A and B.
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE current_positions SET latitude = 12.5, speed = 0.0, status = 'stopped', "
            "fix_time = %s, traccar_position_id = 9103, updated_at = now() WHERE device_id = %s",
            (NOW - timedelta(seconds=2), uuid.UUID(device_a["id"])),
        )
        conn.execute(
            "UPDATE current_positions SET latitude = 13.9, fix_time = %s, "
            "traccar_position_id = 9104, updated_at = now() WHERE device_id = %s",
            (NOW - timedelta(seconds=1), uuid.UUID(device_b["id"])),
        )
    await ws.wait_for_sent(2)
    await asyncio.sleep(0.1)
    assert len(ws.sent) == 2
    update = ws.sent[1]
    assert update["vehicle_id"] == vehicle_a["id"]
    assert update["latitude"] == 12.5
    assert update["speed_kmh"] == 0.0
    assert update["status"] == "stopped"
    assert all(row["vehicle_id"] != vehicle_b["id"] for row in ws.sent)

    ws.push({"type": "ping"})
    await ws.wait_for_sent(3)
    assert ws.sent[2] == {"type": "pong"}
    ws.disconnect()
    await asyncio.wait_for(task, timeout=1.0)

    # Platform admin has no tracking.read -> 4403. Bad token -> 4401.
    ws_platform = FakeWebSocket()
    ws_platform.push({"type": "auth", "token": platform_admin["access_token"]})
    platform_task = asyncio.create_task(tracking_ws_module.tracking_websocket(ws_platform))
    assert await ws_platform.wait_closed() == 4403
    await asyncio.wait_for(platform_task, timeout=1.0)

    ws_bad = FakeWebSocket()
    ws_bad.push({"type": "auth", "token": "not.a.jwt"})
    bad_task = asyncio.create_task(tracking_ws_module.tracking_websocket(ws_bad))
    assert await ws_bad.wait_closed() == 4401
    await asyncio.wait_for(bad_task, timeout=1.0)

    # Company ID that does not match the token company -> 4403.
    ws_mismatch = FakeWebSocket()
    ws_mismatch.push(
        {
            "type": "auth",
            "token": session_a["access_token"],
            "company_id": vehicle_b["id"],
        }
    )
    mismatch_task = asyncio.create_task(tracking_ws_module.tracking_websocket(ws_mismatch))
    assert await ws_mismatch.wait_closed() == 4403
    await asyncio.wait_for(mismatch_task, timeout=1.0)

    # Company B's socket can list A's vehicle ID but receives only B's data.
    ws_b = FakeWebSocket()
    ws_b.push({"type": "auth", "token": session_b["access_token"]})
    ws_b.push({"type": "subscribe", "vehicle_ids": [vehicle_a["id"], vehicle_b["id"]]})
    b_task = asyncio.create_task(tracking_ws_module.tracking_websocket(ws_b))
    await ws_b.wait_for_sent(1)
    await asyncio.sleep(0.1)
    assert len(ws_b.sent) == 1
    assert ws_b.sent[0]["vehicle_id"] == vehicle_b["id"]
    assert ws_b.sent[0]["latitude"] == 13.9
    assert all(row["vehicle_id"] != vehicle_a["id"] for row in ws_b.sent)
    ws_b.disconnect()
    await asyncio.wait_for(b_task, timeout=1.0)


def _alert_event(
    vehicle_id: uuid.UUID,
    created_at: datetime,
    *,
    alert_type: str,
    alert_id: uuid.UUID | None = None,
) -> AlertEvent:
    alert_id = alert_id or uuid.uuid4()
    return AlertEvent(
        alert_id=alert_id,
        created_at=created_at,
        payload={
            "type": "alert",
            "id": str(alert_id),
            "vehicle_id": str(vehicle_id),
            "device_id": str(uuid.uuid4()),
            "trip_id": None,
            "rule_id": str(uuid.uuid4()),
            "alert_type": alert_type,
            "severity": "high",
            "status": "open",
            "occurred_at": "2026-12-24T11:59:00Z",
            "position_id": None,
            "message": "Test alert.",
            "details": {},
            "created_at": created_at.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        },
    )


async def _wait_for_messages(ws: FakeWebSocket, predicate, count: int = 1, timeout: float = 3.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        matched = [message for message in ws.sent if predicate(message)]
        if len(matched) >= count:
            return matched
        if loop.time() >= deadline:
            raise AssertionError(f"Expected {count} matching messages, got {ws.sent}")
        await asyncio.sleep(0.01)


async def test_socket_pushes_each_new_alert_once():
    ws = FakeWebSocket()
    principal = make_principal()
    vehicle_a = uuid.uuid4()
    vehicle_other = uuid.uuid4()
    now = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    events: list[AlertEvent] = []
    alert_calls: list[tuple[set[uuid.UUID], datetime, uuid.UUID | None]] = []

    async def fake_auth(token: str, company_id: uuid.UUID | None) -> Principal:
        return principal

    async def fake_vehicles(_principal: Principal, requested: set[uuid.UUID]) -> set[uuid.UUID]:
        return requested & {vehicle_a}

    async def fake_states(
        _principal: Principal, _ids: set[uuid.UUID]
    ) -> dict[uuid.UUID, dict[str, Any]]:
        return {}

    async def fake_alerts(
        _principal: Principal,
        ids: set[uuid.UUID],
        after_time: datetime,
        after_id: uuid.UUID | None,
    ) -> list[AlertEvent]:
        alert_calls.append((set(ids), after_time, after_id))
        allowed = {str(item) for item in ids}
        ordered = sorted(events, key=lambda event: (event.created_at, event.alert_id))
        return [
            event
            for event in ordered
            if event.payload["vehicle_id"] in allowed
            and (
                event.created_at > after_time
                or (
                    event.created_at == after_time
                    and (after_id is None or event.alert_id > after_id)
                )
            )
        ][:1]  # Simulate the per-poll limit of the database query.

    # An alert created before subscribe is never sent.
    events.append(_alert_event(vehicle_a, now - timedelta(seconds=1), alert_type="overspeed"))
    ws.push({"type": "auth", "token": "t"})
    ws.push({"type": "subscribe", "vehicle_ids": [str(vehicle_a), str(vehicle_other)]})
    handler = TrackingSocket(
        ws,
        auth=fake_auth,
        vehicles=fake_vehicles,
        states=fake_states,
        alerts=fake_alerts,
        auth_timeout=0.5,
        poll_interval=0.02,
        revalidate_interval=10.0,
        clock=lambda: now,
    )
    task = asyncio.create_task(handler.run())
    await asyncio.sleep(0.08)
    assert ws.sent == []
    assert alert_calls and alert_calls[-1] == ({vehicle_a}, now, None)

    # An alert at the subscribe timestamp is sent once; the next poll resumes
    # after it.
    first = _alert_event(vehicle_a, now, alert_type="overspeed", alert_id=uuid.UUID(int=1))
    events.append(first)
    await ws.wait_for_sent(1)
    assert ws.sent[0] == first.payload
    await asyncio.sleep(0.08)
    assert len(ws.sent) == 1
    assert alert_calls[-1] == ({vehicle_a}, now, first.alert_id)

    # Two alerts with the same timestamp are delivered in id order, one per
    # poll because of the simulated limit, and never repeated.
    second = _alert_event(
        vehicle_a, now + timedelta(seconds=1), alert_type="offline", alert_id=uuid.UUID(int=2)
    )
    third = _alert_event(
        vehicle_a, now + timedelta(seconds=1), alert_type="overspeed", alert_id=uuid.UUID(int=3)
    )
    events.extend([third, second])
    await ws.wait_for_sent(3)
    assert ws.sent[1:] == [second.payload, third.payload]
    await asyncio.sleep(0.08)
    assert len(ws.sent) == 3

    ws.disconnect()
    await asyncio.wait_for(task, timeout=1.0)


async def test_websocket_endpoint_pushes_new_alerts_for_subscribed_vehicles(
    client, platform_admin, monkeypatch
):
    fast_settings = get_settings().model_copy(
        update={
            "tracking_ws_auth_timeout_seconds": 0.5,
            "tracking_ws_poll_seconds": 0.03,
            "tracking_ws_revalidate_seconds": 5.0,
        }
    )
    monkeypatch.setattr(tracking_ws_module, "get_settings", lambda: fast_settings)

    company_a, session_a, vehicle_a, device_a = await _company_setup(
        client,
        platform_admin,
        email="ws-alert-a@co.in",
        name="WS Alert A",
        registration="KA01WZ0001",
        imei="984111111111111",
        traccar_device_id=921,
    )
    _company_b, session_b, vehicle_b, device_b = await _company_setup(
        client,
        platform_admin,
        email="ws-alert-b@co.in",
        name="WS Alert B",
        registration="KA01WZ0002",
        imei="984222222222222",
        traccar_device_id=922,
    )
    token_a = session_a["access_token"]
    token_b = session_b["access_token"]
    headers_a = bearer(token_a)

    async def create_rule(headers: dict[str, str], **payload: Any) -> dict[str, Any]:
        response = await client.post("/api/v1/alerts/rules", json=payload, headers=headers)
        assert response.status_code == 201, response.text
        return response.json()

    overspeed_rule = await create_rule(
        headers_a,
        name="A overspeed",
        alert_type="overspeed",
        severity="high",
        threshold={"speed_kmh": 80},
        cooldown_seconds=0,
    )
    offline_rule = await create_rule(
        headers_a,
        name="A offline",
        alert_type="offline",
        severity="medium",
        threshold={"offline_minutes": 10},
        cooldown_seconds=0,
    )
    await create_rule(
        bearer(token_b),
        name="B overspeed",
        alert_type="overspeed",
        severity="low",
        threshold={"speed_kmh": 10},
        cooldown_seconds=0,
    )

    # Alerts created before the socket subscribes: A overspeed and B overspeed.
    first_a = await ingest_traccar_position(
        _ingest_payload(
            9301, 921, latitude=12.1, fix_time=NOW - timedelta(seconds=20), speed=50.0
        ),
        now=NOW - timedelta(seconds=19),
    )
    assert first_a.status == "ingested"
    first_b = await ingest_traccar_position(
        _ingest_payload(9302, 922, latitude=13.2, fix_time=NOW - timedelta(seconds=20)),
        now=NOW - timedelta(seconds=19),
    )
    assert first_b.status == "ingested"

    ws = FakeWebSocket()
    ws.push(
        {
            "type": "auth",
            "token": token_a,
            "company_id": company_a["id"],
        }
    )
    ws.push(
        {
            "type": "subscribe",
            "vehicle_ids": [vehicle_a["id"], vehicle_b["id"]],
        }
    )
    task = asyncio.create_task(tracking_ws_module.tracking_websocket(ws))
    await ws.wait_for_sent(1)
    await asyncio.sleep(0.15)
    assert len(ws.sent) == 1
    assert ws.sent[0]["type"] == "position"
    assert ws.sent[0]["vehicle_id"] == vehicle_a["id"]

    # A newer overspeed fix creates a new alert for A; the socket sends it.
    second_a = await ingest_traccar_position(
        _ingest_payload(9303, 921, latitude=12.2, fix_time=NOW, speed=55.0),
        now=NOW + timedelta(seconds=1),
    )
    assert second_a.status == "ingested"
    alert_messages = await _wait_for_messages(ws, lambda m: m["type"] == "alert", 1)
    alert = alert_messages[0]
    assert alert["vehicle_id"] == vehicle_a["id"]
    assert alert["device_id"] == device_a["id"]
    assert alert["rule_id"] == overspeed_rule["id"]
    assert alert["alert_type"] == "overspeed"
    assert alert["severity"] == "high"
    assert alert["status"] == "open"
    assert alert["position_id"] == str(second_a.position_id)
    assert alert["trip_id"] is not None
    assert alert["occurred_at"] == "2026-12-24T12:00:00Z"
    assert alert["message"] == "Speed 101.9 km/h exceeded the 80 km/h limit."
    assert alert["details"] == {"speed_kmh": 101.86, "threshold_kmh": 80}
    assert alert["created_at"].endswith("Z")
    assert isinstance(alert["id"], str)

    # Company B's new alert is never sent to company A's socket.
    b_second = await ingest_traccar_position(
        _ingest_payload(9304, 922, latitude=13.3, fix_time=NOW, speed=55.0),
        now=NOW + timedelta(seconds=1),
    )
    assert b_second.status == "ingested"
    await asyncio.sleep(0.15)
    assert len([m for m in ws.sent if m["type"] == "alert"]) == 1
    assert all(m.get("vehicle_id") != vehicle_b["id"] for m in ws.sent)

    # The offline worker creates an offline alert and marks the current
    # position offline; the socket sends both the alert and the position update.
    created = await evaluate_offline_alerts(now=NOW + timedelta(minutes=10))
    assert created == 1
    alert_messages = await _wait_for_messages(ws, lambda m: m["type"] == "alert", 2)
    offline = next(m for m in alert_messages if m["alert_type"] == "offline")
    assert offline["vehicle_id"] == vehicle_a["id"]
    assert offline["rule_id"] == offline_rule["id"]
    assert offline["severity"] == "medium"
    assert offline["occurred_at"] == "2026-12-24T12:10:00Z"
    assert offline["position_id"] is None
    assert offline["trip_id"] is None
    assert offline["details"] == {
        "offline_minutes": 10,
        "last_communication_at": "2026-12-24T12:00:00Z",
    }
    await _wait_for_messages(
        ws, lambda m: m["type"] == "position" and m["status"] == "offline", 1
    )

    ws.disconnect()
    await asyncio.wait_for(task, timeout=1.0)
