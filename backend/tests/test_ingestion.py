"""Live position ingestion tests with synthetic Traccar positions (no real Traccar)."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from app.services.ingestion_service import ingest_traccar_position
from tests.db_utils import app_connection, fetch_all, fetch_one, owner_dsn
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok, register_device

NOW = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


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
    imei: str | None = None,
) -> dict:
    payload: dict[str, object] = {
        "id": position_id,
        "deviceId": traccar_device_id,
        "fixTime": iso(fix_time),
        "latitude": latitude,
        "longitude": longitude,
        "attributes": attributes if attributes is not None else {},
    }
    if speed is not None:
        payload["speed"] = speed
    if course is not None:
        payload["course"] = course
    if imei is not None:
        payload["uniqueId"] = imei
    return payload


async def _setup_fleet(
    client,
    platform_admin,
    *,
    email: str,
    imei: str,
    traccar_device_id: int,
    registration: str = "KA01TR0001",
    with_vehicle: bool = True,
    assign: bool = True,
) -> dict:
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name=f"Fleet {registration}", admin_email=email
    )
    session = await login_ok(client, email)
    token = session["access_token"]
    vehicle = (
        await create_vehicle(client, token, registration_number=registration)
        if with_vehicle
        else None
    )
    device = await register_device(client, token, imei=imei)
    device_id = uuid.UUID(device["id"])
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE gps_devices SET traccar_device_id = %s WHERE id = %s",
            (traccar_device_id, device_id),
        )
    if vehicle is not None and assign:
        response = await client.post(
            f"/api/v1/devices/{device['id']}/assign",
            json={"vehicle_id": vehicle["id"]},
            headers=bearer(token),
        )
        assert response.status_code == 200, response.text
    return {
        "company_id": uuid.UUID(company["id"]),
        "session": session,
        "token": token,
        "device_id": device_id,
        "device": device,
        "vehicle_id": uuid.UUID(vehicle["id"]) if vehicle is not None else None,
    }


async def test_ingest_valid_position_stores_history_current_and_device_contact(
    client, platform_admin
):
    fleet = await _setup_fleet(
        client,
        platform_admin,
        email="ingest@co.in",
        imei="711111111111111",
        traccar_device_id=501,
        registration="KA01IN0001",
    )
    fix_time = NOW - timedelta(seconds=30)
    payload = make_position(
        position_id=9001,
        traccar_device_id=501,
        fix_time=fix_time,
        speed=10.0,
        course=90.0,
        attributes={
            "ignition": True,
            "motion": True,
            "batteryVoltage": 12.6,
            "power": True,
            "alarm": "none",
            "raw": 1,
        },
    )
    result = await ingest_traccar_position(payload, now=NOW)
    assert result.status == "ingested"
    assert result.current_updated is True
    assert result.position_id is not None
    assert result.tenant_id == fleet["company_id"]
    assert result.device_id == fleet["device_id"]

    row = fetch_one(
        "SELECT tenant_id, device_id, vehicle_id, traccar_position_id, source, fix_time, "
        "latitude, longitude, speed, course, altitude, accuracy, ignition, motion, "
        "battery_voltage, external_power, attributes "
        "FROM positions WHERE id = %s",
        (result.position_id,),
    )
    assert row is not None
    (
        tenant_id,
        device_id,
        vehicle_id,
        traccar_position_id,
        source,
        stored_fix_time,
        latitude,
        longitude,
        speed,
        course,
        altitude,
        accuracy,
        ignition,
        motion,
        battery_voltage,
        external_power,
        attributes,
    ) = row
    assert tenant_id == fleet["company_id"]
    assert device_id == fleet["device_id"]
    assert vehicle_id == fleet["vehicle_id"]
    assert traccar_position_id == 9001
    assert source == "traccar"
    assert stored_fix_time == fix_time
    assert latitude == pytest.approx(12.9716)
    assert longitude == pytest.approx(77.5946)
    assert speed == 18.52
    assert course == 90.0
    assert altitude is None
    assert accuracy is None
    assert ignition is True
    assert motion is True
    assert battery_voltage == 12.6
    assert external_power is True
    assert attributes == {
        "ignition": True,
        "motion": True,
        "batteryVoltage": 12.6,
        "power": True,
        "alarm": "none",
        "raw": 1,
    }

    current = fetch_one(
        "SELECT tenant_id, device_id, vehicle_id, traccar_position_id, fix_time, latitude, "
        "longitude, speed, course, ignition, motion, status, last_received_at "
        "FROM current_positions WHERE device_id = %s",
        (fleet["device_id"],),
    )
    assert current is not None
    (
        c_tenant,
        c_device,
        c_vehicle,
        c_position,
        c_fix_time,
        c_latitude,
        c_longitude,
        c_speed,
        c_course,
        c_ignition,
        c_motion,
        c_status,
        c_received,
    ) = current
    assert c_tenant == fleet["company_id"]
    assert c_device == fleet["device_id"]
    assert c_vehicle == fleet["vehicle_id"]
    assert c_position == 9001
    assert c_fix_time == fix_time
    assert c_latitude == pytest.approx(12.9716)
    assert c_longitude == pytest.approx(77.5946)
    assert c_speed == 18.52
    assert c_course == 90.0
    assert c_ignition is True
    assert c_motion is True
    assert c_status == "moving"
    assert c_received == NOW

    assert fetch_one(
        "SELECT last_communication_at FROM gps_devices WHERE id = %s", (fleet["device_id"],)
    ) == (fix_time,)
    detail = await client.get(
        f"/api/v1/devices/{fleet['device']['id']}", headers=bearer(fleet["token"])
    )
    assert detail.status_code == 200
    assert detail.json()["last_communication_at"] is not None
    assert detail.json()["last_communication_at"].startswith("2026-12-24T11:59:30")


async def test_ingest_does_not_invent_missing_telemetry(client, platform_admin):
    fleet = await _setup_fleet(
        client,
        platform_admin,
        email="bare@co.in",
        imei="766666666666666",
        traccar_device_id=507,
        registration="KA01BR0001",
    )
    bare = {
        "id": 9701,
        "deviceId": 507,
        "fixTime": iso(NOW - timedelta(seconds=10)),
        "latitude": 12.9716,
        "longitude": 77.5946,
        "attributes": {},
    }
    result = await ingest_traccar_position(bare, now=NOW)
    assert result.status == "ingested"
    row = fetch_one(
        "SELECT speed, course, altitude, accuracy, ignition, motion, battery_voltage, external_power "
        "FROM positions WHERE id = %s",
        (result.position_id,),
    )
    assert row == (None,) * 8
    current = fetch_one(
        "SELECT speed, course, ignition, motion, status FROM current_positions WHERE device_id = %s",
        (fleet["device_id"],),
    )
    assert current == (None, None, None, None, "unknown")

    # Untrusted or out-of-range telemetry becomes NULL instead of a guess.
    odd = {
        "id": 9702,
        "deviceId": 507,
        "fixTime": iso(NOW),
        "latitude": 12.98,
        "longitude": 77.61,
        "speed": -5,
        "course": 360.0,
        "attributes": {
            "ignition": 1,
            "motion": "true",
            "batteryVoltage": -1,
            "power": "on",
        },
    }
    result2 = await ingest_traccar_position(odd, now=NOW)
    assert result2.status == "ingested"
    assert result2.current_updated is True
    row2 = fetch_one(
        "SELECT speed, course, ignition, motion, battery_voltage, external_power "
        "FROM positions WHERE id = %s",
        (result2.position_id,),
    )
    assert row2 == (None,) * 6
    assert fetch_one(
        "SELECT status FROM current_positions WHERE device_id = %s", (fleet["device_id"],)
    ) == ("unknown",)

    # Reported zero speed with no motion flag is a stopped state, not moving.
    stopped = {
        "id": 9703,
        "deviceId": 507,
        "fixTime": iso(NOW + timedelta(seconds=10)),
        "latitude": 12.99,
        "longitude": 77.62,
        "speed": 0.0,
        "attributes": {},
    }
    result3 = await ingest_traccar_position(stopped, now=NOW + timedelta(seconds=20))
    assert result3.status == "ingested"
    assert result3.current_updated is True
    assert fetch_one(
        "SELECT speed, status FROM current_positions WHERE device_id = %s", (fleet["device_id"],)
    ) == (0.0, "stopped")


async def test_ingest_duplicate_and_out_of_order_positions(client, platform_admin):
    fleet = await _setup_fleet(
        client,
        platform_admin,
        email="order@co.in",
        imei="755555555555555",
        traccar_device_id=506,
        registration="KA01OR0001",
    )
    newer_fix = NOW - timedelta(seconds=10)
    newer = make_position(
        position_id=9601,
        traccar_device_id=506,
        fix_time=newer_fix,
        latitude=12.97,
        longitude=77.59,
    )
    first = await ingest_traccar_position(newer, now=NOW)
    assert first.status == "ingested"
    assert first.current_updated is True

    duplicate = await ingest_traccar_position(newer, now=NOW + timedelta(seconds=30))
    assert duplicate.status == "duplicate"
    assert duplicate.current_updated is False
    assert duplicate.position_id is None

    older = make_position(
        position_id=9602,
        traccar_device_id=506,
        fix_time=NOW - timedelta(seconds=120),
        latitude=13.5,
        longitude=78.5,
    )
    late = await ingest_traccar_position(older, now=NOW + timedelta(seconds=40))
    assert late.status == "ingested"
    assert late.current_updated is False

    same_time = make_position(
        position_id=9603,
        traccar_device_id=506,
        fix_time=newer_fix,
        latitude=14.5,
        longitude=79.5,
    )
    tie = await ingest_traccar_position(same_time, now=NOW + timedelta(seconds=50))
    assert tie.status == "ingested"
    assert tie.current_updated is False

    assert fetch_one("SELECT count(*) FROM positions") == (3,)
    current = fetch_one(
        "SELECT fix_time, latitude, longitude, traccar_position_id "
        "FROM current_positions WHERE device_id = %s",
        (fleet["device_id"],),
    )
    assert current is not None
    assert current[0] == newer_fix
    assert current[1] == pytest.approx(12.97)
    assert current[2] == pytest.approx(77.59)
    assert current[3] == 9601
    assert fetch_one(
        "SELECT last_communication_at FROM gps_devices WHERE id = %s", (fleet["device_id"],)
    ) == (newer_fix,)


async def test_ingest_rejects_invalid_positions(client, platform_admin):
    fleet = await _setup_fleet(
        client,
        platform_admin,
        email="invalid@co.in",
        imei="777777777777777",
        traccar_device_id=504,
        registration="KA01IV0001",
    )
    base = make_position(
        position_id=9200,
        traccar_device_id=504,
        fix_time=NOW - timedelta(seconds=10),
    )
    bad_payloads = [
        {**base, "latitude": 90.5},
        {**base, "latitude": -90.5},
        {**base, "longitude": 180.5},
        {**base, "latitude": "12.97"},
        {**base, "fixTime": "not-a-date"},
        {k: v for k, v in base.items() if k != "fixTime"},
        {**base, "fixTime": iso(NOW + timedelta(minutes=10))},
        {k: v for k, v in base.items() if k != "id"},
        "not-an-object",
    ]
    for payload in bad_payloads:
        result = await ingest_traccar_position(payload, now=NOW)
        assert result.status == "invalid", payload
    assert fetch_one("SELECT count(*) FROM positions") == (0,)
    assert fetch_one("SELECT count(*) FROM current_positions") == (0,)
    assert fetch_one(
        "SELECT last_communication_at FROM gps_devices WHERE id = %s", (fleet["device_id"],)
    ) == (None,)

    # A small clock skew (within 5 minutes) is accepted.
    skewed = make_position(
        position_id=9201,
        traccar_device_id=504,
        fix_time=NOW + timedelta(minutes=2),
    )
    result = await ingest_traccar_position(skewed, now=NOW)
    assert result.status == "ingested"
    assert fetch_one("SELECT count(*) FROM positions") == (1,)


async def test_ingest_maps_imei_and_logs_unknown_devices(client, platform_admin):
    fleet = await _setup_fleet(
        client,
        platform_admin,
        email="mapping@co.in",
        imei="722222222222222",
        traccar_device_id=502,
        registration="KA01MP0001",
    )
    unknown = make_position(
        position_id=9401,
        traccar_device_id=999999,
        fix_time=NOW - timedelta(seconds=10),
    )
    result = await ingest_traccar_position(unknown, now=NOW)
    assert result.status == "unknown_device"
    assert fetch_one("SELECT count(*) FROM positions") == (0,)
    event = fetch_one(
        "SELECT event_type, severity, details FROM security_events "
        "WHERE event_type = 'traccar_unknown_device'"
    )
    assert event is not None
    assert event[1] == "low"
    assert event[2]["traccar_device_id"] == 999999
    assert event[2]["traccar_position_id"] == 9401

    # Unknown Traccar device ID, but a valid IMEI resolves through the IMEI mapping.
    by_imei = make_position(
        position_id=9402,
        traccar_device_id=999999,
        fix_time=NOW - timedelta(seconds=5),
        imei="722222222222222",
    )
    result = await ingest_traccar_position(by_imei, now=NOW)
    assert result.status == "ingested"
    assert result.device_id == fleet["device_id"]
    assert result.current_updated is True
    assert fetch_one(
        "SELECT device_id, vehicle_id FROM positions WHERE id = %s", (result.position_id,)
    ) == (fleet["device_id"], fleet["vehicle_id"])
    assert fetch_one(
        "SELECT count(*) FROM security_events WHERE event_type = 'traccar_unknown_device'"
    ) == (1,)


async def test_ingest_rejects_inactive_or_faulty_devices(client, platform_admin):
    fleet = await _setup_fleet(
        client,
        platform_admin,
        email="inactive@co.in",
        imei="733333333333333",
        traccar_device_id=503,
        registration="KA01IA0001",
    )
    for offset, status_value in enumerate(("inactive", "faulty")):
        response = await client.patch(
            f"/api/v1/devices/{fleet['device']['id']}",
            json={"status": status_value},
            headers=bearer(fleet["token"]),
        )
        assert response.status_code == 200, response.text
        result = await ingest_traccar_position(
            make_position(
                position_id=9300 + offset,
                traccar_device_id=503,
                fix_time=NOW - timedelta(seconds=10),
            ),
            now=NOW,
        )
        assert result.status == "invalid"
        assert result.reason == f"Device status is {status_value}."
    assert fetch_one("SELECT count(*) FROM positions") == (0,)
    assert fetch_one("SELECT count(*) FROM current_positions") == (0,)


async def test_ingest_without_vehicle_assignment_keeps_null_vehicle(client, platform_admin):
    fleet = await _setup_fleet(
        client,
        platform_admin,
        email="novehicle@co.in",
        imei="744444444444444",
        traccar_device_id=505,
        registration="KA01NV0001",
        with_vehicle=False,
        assign=False,
    )
    result = await ingest_traccar_position(
        make_position(
            position_id=9501,
            traccar_device_id=505,
            fix_time=NOW - timedelta(seconds=10),
        ),
        now=NOW,
    )
    assert result.status == "ingested"
    assert result.current_updated is True
    assert fetch_one("SELECT vehicle_id FROM positions WHERE id = %s", (result.position_id,)) == (
        None,
    )
    assert fetch_one(
        "SELECT vehicle_id, status FROM current_positions WHERE device_id = %s",
        (fleet["device_id"],),
    ) == (None, "moving")


async def test_two_tenants_ingest_and_rls_isolation(client, platform_admin):
    fleet_a = await _setup_fleet(
        client,
        platform_admin,
        email="inga@co.in",
        imei="811111111111111",
        traccar_device_id=601,
        registration="KA01TA0001",
    )
    fleet_b = await _setup_fleet(
        client,
        platform_admin,
        email="ingb@co.in",
        imei="822222222222222",
        traccar_device_id=602,
        registration="KA01TB0001",
    )
    res_a = await ingest_traccar_position(
        make_position(
            position_id=7001,
            traccar_device_id=601,
            fix_time=NOW - timedelta(seconds=10),
        ),
        now=NOW,
    )
    res_b = await ingest_traccar_position(
        make_position(
            position_id=7002,
            traccar_device_id=602,
            fix_time=NOW - timedelta(seconds=5),
            latitude=13.5,
            longitude=78.5,
        ),
        now=NOW,
    )
    assert res_a.status == "ingested"
    assert res_b.status == "ingested"
    assert fetch_one(
        "SELECT tenant_id, device_id, vehicle_id FROM positions WHERE id = %s",
        (res_a.position_id,),
    ) == (fleet_a["company_id"], fleet_a["device_id"], fleet_a["vehicle_id"])
    assert fetch_one(
        "SELECT tenant_id, device_id, vehicle_id FROM positions WHERE id = %s",
        (res_b.position_id,),
    ) == (fleet_b["company_id"], fleet_b["device_id"], fleet_b["vehicle_id"])
    assert fetch_one("SELECT count(*) FROM current_positions") == (2,)

    # No context: positions are hidden, but the controlled mapping functions work.
    with app_connection() as conn:
        assert conn.execute("SELECT count(*) FROM positions").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM current_positions").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM gps_devices").fetchone()[0] == 0
        resolved = conn.execute(
            "SELECT device_id, tenant_id, device_status FROM app_resolve_device_by_traccar_id(%s)",
            (601,),
        ).fetchone()
        assert resolved == (fleet_a["device_id"], fleet_a["company_id"], "active")
        by_imei = conn.execute(
            "SELECT device_id, tenant_id, device_status FROM app_resolve_device_by_imei(%s)",
            ("822222222222222",),
        ).fetchone()
        assert by_imei == (fleet_b["device_id"], fleet_b["company_id"], "active")
        missing = conn.execute(
            "SELECT device_id FROM app_resolve_device_by_traccar_id(%s)", (999999,)
        ).fetchone()
        assert missing is None

    # Tenant A sees only its own history and current position.
    with app_connection(tenant_id=fleet_a["company_id"]) as conn:
        rows = conn.execute("SELECT device_id FROM positions").fetchall()
        assert rows == [(fleet_a["device_id"],)]
        current_rows = conn.execute("SELECT device_id FROM current_positions").fetchall()
        assert current_rows == [(fleet_a["device_id"],)]
        updated_current = conn.execute(
            "UPDATE current_positions SET status = 'offline' WHERE device_id = %s",
            (fleet_b["device_id"],),
        )
        assert updated_current.rowcount == 0
        updated_history = conn.execute(
            "UPDATE positions SET speed = 0 WHERE device_id = %s", (fleet_b["device_id"],)
        )
        assert updated_history.rowcount == 0

    # Composite tenant FK blocks mixing tenant A with tenant B's device.
    with app_connection(tenant_id=fleet_a["company_id"]) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO positions (tenant_id, device_id, traccar_position_id, fix_time, latitude, longitude) "
                "VALUES (%s, %s, 7100, %s, 12.9, 77.5)",
                (fleet_a["company_id"], fleet_b["device_id"], NOW),
            )

    # Tenant A cannot insert a position for tenant B (RLS WITH CHECK).
    with app_connection(tenant_id=fleet_a["company_id"]) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO positions (tenant_id, device_id, traccar_position_id, fix_time, latitude, longitude) "
                "VALUES (%s, %s, 7101, %s, 12.9, 77.5)",
                (fleet_b["company_id"], fleet_b["device_id"], NOW),
            )


async def test_position_partitions_and_mapping_functions_are_locked_down(client, platform_admin):
    fleet_a = await _setup_fleet(
        client,
        platform_admin,
        email="parta@co.in",
        imei="833333333333333",
        traccar_device_id=701,
        registration="KA01PA0001",
    )
    fleet_b = await _setup_fleet(
        client,
        platform_admin,
        email="partb@co.in",
        imei="844444444444444",
        traccar_device_id=702,
        registration="KA01PB0001",
    )
    res_a = await ingest_traccar_position(
        make_position(position_id=7201, traccar_device_id=701, fix_time=NOW - timedelta(seconds=10)),
        now=NOW,
    )
    res_b = await ingest_traccar_position(
        make_position(position_id=7202, traccar_device_id=702, fix_time=NOW - timedelta(seconds=5)),
        now=NOW,
    )
    assert res_a.status == "ingested"
    assert res_b.status == "ingested"

    partitions = [
        row[0]
        for row in fetch_all(
            "SELECT c.relname FROM pg_class c "
            "JOIN pg_inherits i ON i.inhrelid = c.oid "
            "JOIN pg_class p ON p.oid = i.inhparent "
            "WHERE p.relname = 'positions' AND c.relkind = 'r' ORDER BY c.relname"
        )
    ]
    assert "positions_default" in partitions
    assert len(partitions) >= 5
    flags = fetch_all(
        "SELECT relname, relrowsecurity FROM pg_class WHERE relname = ANY(%s)",
        (partitions,),
    )
    assert dict(flags) == {name: True for name in partitions}

    # Direct partition access without tenant context sees nothing.
    with app_connection() as conn:
        for partition in partitions:
            count = conn.execute(f"SELECT count(*) FROM {partition}").fetchone()[0]
            assert count == 0, partition

    # Direct partition access in tenant A context sees only tenant A's row.
    with app_connection(tenant_id=fleet_a["company_id"]) as conn:
        seen: list[uuid.UUID] = []
        for partition in partitions:
            for (device_id,) in conn.execute(f"SELECT device_id FROM {partition}").fetchall():
                assert device_id == fleet_a["device_id"]
                seen.append(device_id)
        assert seen == [fleet_a["device_id"]]

    # Mapping functions: SECURITY DEFINER, fixed search_path, no PUBLIC execute.
    functions = fetch_all(
        "SELECT proname, prosecdef, proconfig, proacl::text "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND proname = ANY(%s)",
        (["app_resolve_device_by_traccar_id", "app_resolve_device_by_imei"],),
    )
    assert len(functions) == 2
    for name, secdef, config, acl in functions:
        assert secdef is True, name
        assert config is not None and any("search_path" in item for item in config), name
        acl_entries = (acl or "{}").strip("{}").split(",")
        assert all(not entry.startswith("=") for entry in acl_entries), name
        assert any(entry.startswith("sajo_vts_app=X/") for entry in acl_entries), name
    assert fleet_b["company_id"] != fleet_a["company_id"]
