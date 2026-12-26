"""Automatic alert evaluation tests: overspeed on ingestion and offline scan."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import psycopg

from app.services.alert_evaluation import evaluate_offline_alerts
from app.services.ingestion_service import ingest_traccar_position
from tests.db_utils import app_connection, fetch_all, fetch_one, owner_dsn
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok, register_device

NOW = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


async def _company(client, platform_admin, *, email: str, name: str):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name=name, admin_email=email
    )
    session = await login_ok(client, email)
    return company, session


async def _vehicle_device(
    client, token: str, *, registration: str, imei: str, traccar_device_id: int
) -> tuple[dict, dict]:
    vehicle = await create_vehicle(client, token, registration_number=registration)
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


async def _create_rule(client, headers, **payload) -> dict:
    response = await client.post("/api/v1/alerts/rules", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _payload(
    *,
    position_id: int,
    traccar_device_id: int,
    fix_time: datetime,
    speed_knots: float,
    ignition: bool = True,
    motion: bool = True,
) -> dict:
    return {
        "id": position_id,
        "deviceId": traccar_device_id,
        "fixTime": iso(fix_time),
        "latitude": 12.9716,
        "longitude": 77.5946,
        "speed": speed_knots,
        "attributes": {"ignition": ignition, "motion": motion},
    }


async def _ingest(
    *,
    position_id: int,
    traccar_device_id: int,
    fix_time: datetime,
    speed_knots: float,
    ignition: bool = True,
    motion: bool = True,
):
    result = await ingest_traccar_position(
        _payload(
            position_id=position_id,
            traccar_device_id=traccar_device_id,
            fix_time=fix_time,
            speed_knots=speed_knots,
            ignition=ignition,
            motion=motion,
        ),
        now=fix_time + timedelta(seconds=1),
    )
    assert result.status == "ingested", result
    return result


def _alert_counts() -> dict[tuple[str, str, str], int]:
    """(tenant_id, rule_id, vehicle_id) -> alert count."""
    rows = fetch_all(
        "SELECT tenant_id, rule_id, vehicle_id, count(*) FROM alerts "
        "WHERE rule_id IS NOT NULL GROUP BY tenant_id, rule_id, vehicle_id"
    )
    return {
        (str(row[0]), str(row[1]), str(row[2])): int(row[3])
        for row in rows
    }


async def test_overspeed_alerts_from_ingested_positions_with_cooldown(
    client, platform_admin
):
    company_a, session_a = await _company(
        client, platform_admin, email="overspeed-a@co.in", name="Overspeed A"
    )
    token_a = session_a["access_token"]
    headers_a = bearer(token_a)
    _, session_b = await _company(
        client, platform_admin, email="overspeed-b@co.in", name="Overspeed B"
    )
    token_b = session_b["access_token"]

    vehicle_1, device_1 = await _vehicle_device(
        client, token_a, registration="KA01OV1001", imei="741111111111111", traccar_device_id=1101
    )
    vehicle_2, device_2 = await _vehicle_device(
        client, token_a, registration="KA01OV1002", imei="742222222222222", traccar_device_id=1102
    )
    await _assign(client, token_a, device_1["id"], vehicle_1["id"])
    await _assign(client, token_a, device_2["id"], vehicle_2["id"])
    vehicle_b, device_b = await _vehicle_device(
        client, token_b, registration="KA01OB1003", imei="743333333333333", traccar_device_id=1103
    )
    await _assign(client, token_b, device_b["id"], vehicle_b["id"])

    global_rule = await _create_rule(
        client,
        headers_a,
        name="Global overspeed",
        alert_type="overspeed",
        severity="high",
        threshold={"speed_kmh": 80},
        cooldown_seconds=60,
    )
    v1_rule = await _create_rule(
        client,
        headers_a,
        name="V1 overspeed",
        alert_type="overspeed",
        severity="low",
        vehicle_id=vehicle_1["id"],
        threshold={"speed_kmh": 80},
        cooldown_seconds=0,
    )
    v2_rule = await _create_rule(
        client,
        headers_a,
        name="V2 overspeed",
        alert_type="overspeed",
        severity="critical",
        vehicle_id=vehicle_2["id"],
        threshold={"speed_kmh": 10},
        cooldown_seconds=0,
    )
    inactive_rule = await _create_rule(
        client,
        headers_a,
        name="Inactive overspeed",
        alert_type="overspeed",
        severity="critical",
        threshold={"speed_kmh": 10},
        cooldown_seconds=0,
        is_active=False,
    )
    b_rule = await _create_rule(
        client,
        bearer(token_b),
        name="B overspeed",
        alert_type="overspeed",
        severity="critical",
        threshold={"speed_kmh": 10},
        cooldown_seconds=0,
    )

    def count(rule_id: str) -> int:
        key = (company_a["id"], rule_id, vehicle_1["id"])
        return _alert_counts().get(key, 0)

    t0 = NOW
    # 30 knots = 55.56 km/h: below both 80 km/h rules.
    await _ingest(
        position_id=11001, traccar_device_id=1101, fix_time=t0, speed_knots=30.0
    )
    assert count(global_rule["id"]) == 0
    assert count(v1_rule["id"]) == 0

    # 50 knots = 92.6 km/h: both 80 km/h rules fire.
    p2 = await _ingest(
        position_id=11002,
        traccar_device_id=1101,
        fix_time=t0 + timedelta(seconds=10),
        speed_knots=50.0,
    )
    assert count(global_rule["id"]) == 1
    assert count(v1_rule["id"]) == 1
    assert count(v2_rule["id"]) == 0
    assert count(inactive_rule["id"]) == 0
    assert (company_a["id"], b_rule["id"], vehicle_1["id"]) not in _alert_counts()

    listed = await client.get(
        "/api/v1/alerts",
        params={"type": "overspeed", "vehicle_id": vehicle_1["id"], "page_size": 100},
        headers=headers_a,
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 2
    global_alerts = [row for row in body["items"] if row["rule_id"] == global_rule["id"]]
    scoped_alerts = [row for row in body["items"] if row["rule_id"] == v1_rule["id"]]
    assert len(global_alerts) == 1 and len(scoped_alerts) == 1
    alert = global_alerts[0]
    trip_row = fetch_one(
        "SELECT id FROM trips WHERE vehicle_id = %s AND status = 'ongoing'",
        (uuid.UUID(vehicle_1["id"]),),
    )
    assert trip_row is not None
    assert alert["alert_type"] == "overspeed"
    assert alert["severity"] == "high"
    assert alert["status"] == "open"
    assert alert["vehicle_id"] == vehicle_1["id"]
    assert alert["registration_number"] == "KA01OV1001"
    assert alert["device_id"] == device_1["id"]
    assert alert["rule_id"] == global_rule["id"]
    assert alert["position_id"] == str(p2.position_id)
    assert parse_dt(alert["occurred_at"]) == t0 + timedelta(seconds=10)
    assert alert["trip_id"] == str(trip_row[0])
    assert alert["message"] == "Speed 92.6 km/h exceeded the 80 km/h limit."
    assert alert["details"] == {"speed_kmh": 92.6, "threshold_kmh": 80}
    assert alert["acknowledged_by"] is None
    assert alert["resolved_by"] is None
    assert scoped_alerts[0]["severity"] == "low"
    assert scoped_alerts[0]["details"] == {"speed_kmh": 92.6, "threshold_kmh": 80}

    # t0+40: inside the global 60 s window (t0+10 is after t0-20); the scoped
    # rule has cooldown 0 and creates a new alert.
    await _ingest(
        position_id=11003,
        traccar_device_id=1101,
        fix_time=t0 + timedelta(seconds=40),
        speed_knots=55.0,
    )
    assert count(global_rule["id"]) == 1
    assert count(v1_rule["id"]) == 2

    # At exactly 60 s after the last global alert, cooldown still suppresses.
    await _ingest(
        position_id=11004,
        traccar_device_id=1101,
        fix_time=t0 + timedelta(seconds=70),
        speed_knots=55.0,
    )
    assert count(global_rule["id"]) == 1
    assert count(v1_rule["id"]) == 3

    # After the cooldown passes, the global rule fires again.
    await _ingest(
        position_id=11005,
        traccar_device_id=1101,
        fix_time=t0 + timedelta(seconds=71),
        speed_knots=55.0,
    )
    assert count(global_rule["id"]) == 2
    assert count(v1_rule["id"]) == 4

    # Speed equal to the threshold does not alert; any value above it does.
    exact_rule = await _create_rule(
        client,
        headers_a,
        name="Exact 92.6",
        alert_type="overspeed",
        severity="medium",
        threshold={"speed_kmh": 92.6},
        cooldown_seconds=0,
    )
    await _ingest(
        position_id=11006,
        traccar_device_id=1101,
        fix_time=t0 + timedelta(seconds=80),
        speed_knots=50.0,  # exactly 92.6 km/h
    )
    assert count(exact_rule["id"]) == 0
    assert count(v1_rule["id"]) == 5
    await _ingest(
        position_id=11007,
        traccar_device_id=1101,
        fix_time=t0 + timedelta(seconds=81),
        speed_knots=50.01,  # 92.62 km/h
    )
    assert count(exact_rule["id"]) == 1
    assert count(v1_rule["id"]) == 6

    # An older fix never reaches alert evaluation.
    older = await ingest_traccar_position(
        _payload(
            position_id=11008,
            traccar_device_id=1101,
            fix_time=t0 + timedelta(seconds=5),
            speed_knots=60.0,
        ),
        now=t0 + timedelta(seconds=82),
    )
    assert older.status == "ingested"
    assert older.current_updated is False
    assert count(v1_rule["id"]) == 6
    assert count(exact_rule["id"]) == 1

    # An unassigned device produces no overspeed alert.
    unassign = await client.post(
        f"/api/v1/devices/{device_1['id']}/unassign", headers=headers_a
    )
    assert unassign.status_code == 204, unassign.text
    unassigned = await _ingest(
        position_id=11009,
        traccar_device_id=1101,
        fix_time=t0 + timedelta(seconds=90),
        speed_knots=60.0,
    )
    assert unassigned.current_updated is True
    assert count(v1_rule["id"]) == 6
    assert count(global_rule["id"]) == 2

    # Company B has no alerts from company A traffic, and A has none from B.
    b_alerts = await client.get("/api/v1/alerts", headers=bearer(token_b))
    assert b_alerts.status_code == 200
    assert b_alerts.json()["total"] == 0
    total_a = fetch_one(
        "SELECT count(*) FROM alerts WHERE tenant_id = %s",
        (uuid.UUID(company_a["id"]),),
    )
    assert total_a == (9,)
    assert vehicle_2["id"] not in {
        row[2] for row in _alert_counts().keys()
    }


async def test_offline_alerts_from_device_state_with_scope_cooldown_and_recovery(
    client, platform_admin
):
    company_a, session_a = await _company(
        client, platform_admin, email="offline-a@co.in", name="Offline A"
    )
    token_a = session_a["access_token"]
    headers_a = bearer(token_a)
    company_b, session_b = await _company(
        client, platform_admin, email="offline-b@co.in", name="Offline B"
    )
    token_b = session_b["access_token"]
    company_c, session_c = await _company(
        client, platform_admin, email="offline-c@co.in", name="Offline C"
    )
    token_c = session_c["access_token"]
    platform_headers = bearer(platform_admin["access_token"])

    vehicle_1, device_1 = await _vehicle_device(
        client, token_a, registration="KA01OF2001", imei="751111111111111", traccar_device_id=1201
    )
    vehicle_2, device_2 = await _vehicle_device(
        client, token_a, registration="KA01OF2002", imei="752222222222222", traccar_device_id=1202
    )
    vehicle_3, device_3 = await _vehicle_device(
        client, token_a, registration="KA01OF2003", imei="753333333333333", traccar_device_id=1203
    )
    vehicle_4, device_4 = await _vehicle_device(
        client, token_a, registration="KA01OF2004", imei="754444444444444", traccar_device_id=1204
    )
    for device, vehicle in (
        (device_1, vehicle_1),
        (device_2, vehicle_2),
        (device_3, vehicle_3),
        (device_4, vehicle_4),
    ):
        await _assign(client, token_a, device["id"], vehicle["id"])
    vehicle_b, device_b = await _vehicle_device(
        client, token_b, registration="KA01OB2005", imei="755555555555555", traccar_device_id=1205
    )
    await _assign(client, token_b, device_b["id"], vehicle_b["id"])
    vehicle_c, device_c = await _vehicle_device(
        client, token_c, registration="KA01OC2006", imei="756666666666666", traccar_device_id=1206
    )
    await _assign(client, token_c, device_c["id"], vehicle_c["id"])

    global_rule = await _create_rule(
        client,
        headers_a,
        name="Global offline",
        alert_type="offline",
        severity="critical",
        threshold={"offline_minutes": 15},
        cooldown_seconds=3600,
    )
    v1_rule = await _create_rule(
        client,
        headers_a,
        name="V1 offline",
        alert_type="offline",
        severity="high",
        vehicle_id=vehicle_1["id"],
        threshold={"offline_minutes": 10},
        cooldown_seconds=3600,
    )
    v2_rule = await _create_rule(
        client,
        headers_a,
        name="V2 offline",
        alert_type="offline",
        severity="low",
        vehicle_id=vehicle_2["id"],
        threshold={"offline_minutes": 5},
        cooldown_seconds=0,
    )
    inactive_rule = await _create_rule(
        client,
        headers_a,
        name="Inactive offline",
        alert_type="offline",
        severity="low",
        threshold={"offline_minutes": 1},
        is_active=False,
    )
    b_rule = await _create_rule(
        client,
        bearer(token_b),
        name="B offline",
        alert_type="offline",
        severity="medium",
        threshold={"offline_minutes": 1},
        cooldown_seconds=0,
    )
    c_rule = await _create_rule(
        client,
        bearer(token_c),
        name="C offline",
        alert_type="offline",
        severity="medium",
        threshold={"offline_minutes": 1},
        cooldown_seconds=0,
    )

    t0 = NOW
    # D4 never communicates (NULL last_communication_at). Company C's device
    # had contact before the company was deactivated.
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE gps_devices SET last_communication_at = %s WHERE id = %s",
            (t0 - timedelta(hours=2), uuid.UUID(device_c["id"])),
        )
    deactivate = await client.post(
        f"/api/v1/companies/{company_c['id']}/deactivate", headers=platform_headers
    )
    assert deactivate.status_code == 200, deactivate.text

    await _ingest(
        position_id=12001,
        traccar_device_id=1201,
        fix_time=t0,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )
    await _ingest(
        position_id=12002,
        traccar_device_id=1202,
        fix_time=t0,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )
    await _ingest(
        position_id=12003,
        traccar_device_id=1203,
        fix_time=t0,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )
    await _ingest(
        position_id=12004,
        traccar_device_id=1205,
        fix_time=t0,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )
    unassign = await client.post(
        f"/api/v1/devices/{device_3['id']}/unassign", headers=headers_a
    )
    assert unassign.status_code == 204, unassign.text

    def counts_for_rule(tenant_id: str, rule_id: str) -> dict[str, int]:
        return {
            vehicle: count
            for (tenant, rule, vehicle), count in _alert_counts().items()
            if tenant == tenant_id and rule == rule_id
        }

    # scan at t0+4:59: only company B's 1-minute rule fires.
    created = await evaluate_offline_alerts(now=t0 + timedelta(minutes=4, seconds=59))
    assert created == 1
    assert counts_for_rule(company_a["id"], global_rule["id"]) == {}
    assert counts_for_rule(company_a["id"], v1_rule["id"]) == {}
    assert counts_for_rule(company_a["id"], v2_rule["id"]) == {}
    assert counts_for_rule(company_b["id"], b_rule["id"]) == {vehicle_b["id"]: 1}
    assert counts_for_rule(company_c["id"], c_rule["id"]) == {}

    # t0+5: V2's 5-minute rule fires once.
    created = await evaluate_offline_alerts(now=t0 + timedelta(minutes=5))
    assert created == 1
    assert counts_for_rule(company_a["id"], v2_rule["id"]) == {vehicle_2["id"]: 1}
    assert counts_for_rule(company_a["id"], v1_rule["id"]) == {}
    assert counts_for_rule(company_a["id"], global_rule["id"]) == {}
    assert counts_for_rule(company_a["id"], inactive_rule["id"]) == {}

    # t0+10: V1's scoped 10-minute rule fires once.
    created = await evaluate_offline_alerts(now=t0 + timedelta(minutes=10))
    assert created == 1
    assert counts_for_rule(company_a["id"], v1_rule["id"]) == {vehicle_1["id"]: 1}

    # t0+16: the global 15-minute rule fires for V1 and V2.
    created = await evaluate_offline_alerts(now=t0 + timedelta(minutes=16))
    assert created == 2
    assert counts_for_rule(company_a["id"], global_rule["id"]) == {
        vehicle_1["id"]: 1,
        vehicle_2["id"]: 1,
    }
    # A repeated scan creates nothing (same offline episode).
    assert await evaluate_offline_alerts(now=t0 + timedelta(minutes=16)) == 0
    assert sum(counts_for_rule(company_a["id"], global_rule["id"]).values()) == 2
    assert counts_for_rule(company_a["id"], v2_rule["id"]) == {vehicle_2["id"]: 1}
    # Unassigned, never-seen and deactivated-company devices have no alerts.
    assert vehicle_3["id"] not in {
        vehicle
        for (tenant, _, vehicle) in _alert_counts()
        if tenant == company_a["id"]
    }
    assert vehicle_4["id"] not in {
        vehicle
        for (tenant, _, vehicle) in _alert_counts()
        if tenant == company_a["id"]
    }
    assert counts_for_rule(company_c["id"], c_rule["id"]) == {}

    listed = await client.get(
        "/api/v1/alerts",
        params={"type": "offline", "vehicle_id": vehicle_1["id"], "page_size": 100},
        headers=headers_a,
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 2
    v1_alert = next(row for row in body["items"] if row["rule_id"] == v1_rule["id"])
    assert v1_alert["alert_type"] == "offline"
    assert v1_alert["severity"] == "high"
    assert v1_alert["status"] == "open"
    assert v1_alert["vehicle_id"] == vehicle_1["id"]
    assert v1_alert["registration_number"] == "KA01OF2001"
    assert v1_alert["device_id"] == device_1["id"]
    assert v1_alert["position_id"] is None
    assert v1_alert["trip_id"] is None
    assert parse_dt(v1_alert["occurred_at"]) == t0 + timedelta(minutes=10)
    assert v1_alert["message"] == "Device has been offline for at least 10 minutes."
    assert v1_alert["details"] == {
        "offline_minutes": 10,
        "last_communication_at": iso(t0),
    }

    # Recovery at t0+30 resets last contact. A new 10-minute candidate at
    # t0+40 is inside V1 rule cooldown (3600 s), so no alert is created.
    t1 = t0 + timedelta(minutes=30)
    await _ingest(
        position_id=12005,
        traccar_device_id=1201,
        fix_time=t1,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )
    assert await evaluate_offline_alerts(now=t0 + timedelta(minutes=40)) == 0
    assert counts_for_rule(company_a["id"], v1_rule["id"]) == {vehicle_1["id"]: 1}
    # Global candidate for the new episode at t0+45 is also inside its cooldown.
    assert await evaluate_offline_alerts(now=t0 + timedelta(minutes=46)) == 0
    assert counts_for_rule(company_a["id"], global_rule["id"]) == {
        vehicle_1["id"]: 1,
        vehicle_2["id"]: 1,
    }

    # Recovery at t0+80, then scan at t0+100: outside cooldown, V1 and global
    # rules create one new alert each for the new episode.
    t2 = t0 + timedelta(minutes=80)
    await _ingest(
        position_id=12006,
        traccar_device_id=1201,
        fix_time=t2,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )
    assert await evaluate_offline_alerts(now=t0 + timedelta(minutes=90)) == 1
    assert counts_for_rule(company_a["id"], v1_rule["id"]) == {vehicle_1["id"]: 2}
    assert await evaluate_offline_alerts(now=t0 + timedelta(minutes=100)) == 1
    assert counts_for_rule(company_a["id"], global_rule["id"]) == {
        vehicle_1["id"]: 2,
        vehicle_2["id"]: 1,
    }

    v1_rows = fetch_all(
        "SELECT occurred_at FROM alerts WHERE rule_id = %s AND vehicle_id = %s "
        "ORDER BY occurred_at ASC",
        (uuid.UUID(v1_rule["id"]), uuid.UUID(vehicle_1["id"])),
    )
    assert [row[0] for row in v1_rows] == [
        t0 + timedelta(minutes=10),
        t0 + timedelta(minutes=90),
    ]
    assert fetch_one(
        "SELECT count(*) FROM alerts WHERE tenant_id = %s",
        (uuid.UUID(company_b["id"]),),
    ) == (1,)
    assert fetch_one(
        "SELECT count(*) FROM alerts WHERE tenant_id = %s",
        (uuid.UUID(company_c["id"]),),
    ) == (0,)

    # The worker lookup function lists only active companies with an active
    # offline rule, and the app role can call it without tenant context.
    with app_connection() as conn:
        rows = conn.execute("SELECT tenant_id FROM app_list_offline_rule_tenants()").fetchall()
    assert set(row[0] for row in rows) == {
        uuid.UUID(company_a["id"]),
        uuid.UUID(company_b["id"]),
    }
    # SECURITY DEFINER, fixed search_path, execute only for the app role.
    functions = fetch_all(
        "SELECT prosecdef, proconfig, proacl::text "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND proname = 'app_list_offline_rule_tenants'"
    )
    assert len(functions) == 1
    secdef, config, acl = functions[0]
    assert secdef is True
    assert config is not None and any("search_path" in item for item in config)
    acl_entries = (acl or "{}").strip("{}").split(",")
    assert all(not entry.startswith("=") for entry in acl_entries)
    assert any(entry.startswith("sajo_vts_app=X/") for entry in acl_entries)


async def test_offline_worker_marks_current_positions_offline_and_recovers(
    client, platform_admin
):
    company, session = await _company(
        client, platform_admin, email="offline-mark@co.in", name="Offline Mark"
    )
    token = session["access_token"]
    headers = bearer(token)
    vehicle, device = await _vehicle_device(
        client, token, registration="KA01OM3001", imei="761111111111111", traccar_device_id=1301
    )
    await _assign(client, token, device["id"], vehicle["id"])
    await _create_rule(
        client,
        headers,
        name="Offline 10 min",
        alert_type="offline",
        severity="high",
        threshold={"offline_minutes": 10},
        cooldown_seconds=3600,
    )
    device_id = uuid.UUID(device["id"])

    def status() -> str:
        row = fetch_one(
            "SELECT status FROM current_positions WHERE device_id = %s", (device_id,)
        )
        assert row is not None
        return row[0]

    def alert_count() -> int:
        row = fetch_one(
            "SELECT count(*) FROM alerts WHERE tenant_id = %s AND alert_type = 'offline'",
            (uuid.UUID(company["id"]),),
        )
        assert row is not None
        return int(row[0])

    t0 = NOW
    await _ingest(position_id=13001, traccar_device_id=1301, fix_time=t0, speed_knots=10.0)
    assert status() == "moving"

    # Before the threshold the position stays as it was.
    assert await evaluate_offline_alerts(now=t0 + timedelta(minutes=9)) == 0
    assert status() == "moving"

    # At the threshold: one alert, and the position is marked offline.
    assert await evaluate_offline_alerts(now=t0 + timedelta(minutes=10)) == 1
    assert status() == "offline"
    row = fetch_one(
        "SELECT fix_time, updated_at FROM current_positions WHERE device_id = %s",
        (device_id,),
    )
    assert row is not None
    assert row[0] == t0
    assert row[1] == t0 + timedelta(minutes=10)

    # A repeat scan keeps the offline status and creates no new alert.
    assert await evaluate_offline_alerts(now=t0 + timedelta(minutes=11)) == 0
    assert status() == "offline"
    assert alert_count() == 1

    # A new fix restores the derived movement status.
    t1 = t0 + timedelta(minutes=20)
    await _ingest(position_id=13002, traccar_device_id=1301, fix_time=t1, speed_knots=10.0)
    assert status() == "moving"

    # The threshold is reached again at t1+10. The alert is in cooldown, but
    # the position is still marked offline.
    assert await evaluate_offline_alerts(now=t1 + timedelta(minutes=10)) == 0
    assert status() == "offline"
    assert alert_count() == 1
