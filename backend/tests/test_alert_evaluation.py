"""Automatic alert evaluation tests: overspeed on ingestion and offline scan."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import psycopg

from app.services.alert_evaluation import (
    evaluate_offline_alerts,
    evaluate_stoppage_alerts,
)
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
    power: bool = True,
    alarm: str | None = None,
    emergency: bool | None = None,
    sos: bool | None = None,
    device_online: bool | None = None,
    deviceOnline: bool | None = None,
    online: bool | None = None,
) -> dict:
    attributes: dict[str, object] = {"ignition": ignition, "motion": motion, "power": power}
    if alarm is not None:
        attributes["alarm"] = alarm
    if emergency is not None:
        attributes["emergency"] = emergency
    if sos is not None:
        attributes["sos"] = sos
    if device_online is not None:
        attributes["device_online"] = device_online
    if deviceOnline is not None:
        attributes["deviceOnline"] = deviceOnline
    if online is not None:
        attributes["online"] = online
    return {
        "id": position_id,
        "deviceId": traccar_device_id,
        "fixTime": iso(fix_time),
        "latitude": 12.9716,
        "longitude": 77.5946,
        "speed": speed_knots,
        "attributes": attributes,
    }


async def _ingest(
    *,
    position_id: int,
    traccar_device_id: int,
    fix_time: datetime,
    speed_knots: float,
    ignition: bool = True,
    motion: bool = True,
    power: bool = True,
    alarm: str | None = None,
    emergency: bool | None = None,
    sos: bool | None = None,
    device_online: bool | None = None,
    deviceOnline: bool | None = None,
    online: bool | None = None,
):
    result = await ingest_traccar_position(
        _payload(
            position_id=position_id,
            traccar_device_id=traccar_device_id,
            fix_time=fix_time,
            speed_knots=speed_knots,
            ignition=ignition,
            motion=motion,
            power=power,
            alarm=alarm,
            emergency=emergency,
            sos=sos,
            device_online=device_online,
            deviceOnline=deviceOnline,
            online=online,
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


async def test_stoppage_alerts_from_stopped_state_with_scope_cooldown_and_recovery(
    client, platform_admin
):
    company_a, session_a = await _company(
        client, platform_admin, email="stoppage-a@co.in", name="Stoppage A"
    )
    token_a = session_a["access_token"]
    headers_a = bearer(token_a)
    company_b, session_b = await _company(
        client, platform_admin, email="stoppage-b@co.in", name="Stoppage B"
    )
    token_b = session_b["access_token"]
    company_c, session_c = await _company(
        client, platform_admin, email="stoppage-c@co.in", name="Stoppage C"
    )
    token_c = session_c["access_token"]
    platform_headers = bearer(platform_admin["access_token"])

    vehicle_1, device_1 = await _vehicle_device(
        client, token_a, registration="KA01ST4001", imei="771111111111111", traccar_device_id=1401
    )
    vehicle_2, device_2 = await _vehicle_device(
        client, token_a, registration="KA01ST4002", imei="772222222222222", traccar_device_id=1402
    )
    vehicle_3, device_3 = await _vehicle_device(
        client, token_a, registration="KA01ST4003", imei="773333333333333", traccar_device_id=1403
    )
    for device, vehicle in (
        (device_1, vehicle_1),
        (device_2, vehicle_2),
        (device_3, vehicle_3),
    ):
        await _assign(client, token_a, device["id"], vehicle["id"])
    vehicle_b, device_b = await _vehicle_device(
        client, token_b, registration="KA01SB4004", imei="774444444444444", traccar_device_id=1404
    )
    await _assign(client, token_b, device_b["id"], vehicle_b["id"])
    vehicle_c, device_c = await _vehicle_device(
        client, token_c, registration="KA01SC4005", imei="775555555555555", traccar_device_id=1405
    )
    await _assign(client, token_c, device_c["id"], vehicle_c["id"])

    global_rule = await _create_rule(
        client,
        headers_a,
        name="Global stoppage",
        alert_type="unusual_stoppage",
        severity="high",
        threshold={"stoppage_minutes": 5},
        cooldown_seconds=3600,
    )
    v1_rule = await _create_rule(
        client,
        headers_a,
        name="V1 stoppage",
        alert_type="unusual_stoppage",
        severity="low",
        vehicle_id=vehicle_1["id"],
        threshold={"stoppage_minutes": 2},
        cooldown_seconds=0,
    )
    inactive_rule = await _create_rule(
        client,
        headers_a,
        name="Inactive stoppage",
        alert_type="unusual_stoppage",
        threshold={"stoppage_minutes": 1},
        is_active=False,
    )
    b_rule = await _create_rule(
        client,
        bearer(token_b),
        name="B stoppage",
        alert_type="unusual_stoppage",
        threshold={"stoppage_minutes": 1},
        cooldown_seconds=0,
    )
    c_rule = await _create_rule(
        client,
        bearer(token_c),
        name="C stoppage",
        alert_type="unusual_stoppage",
        threshold={"stoppage_minutes": 1},
        cooldown_seconds=0,
    )

    t0 = NOW
    # V1 starts moving; V2, V3, B and C report a stopped fix at t0.
    await _ingest(position_id=14001, traccar_device_id=1401, fix_time=t0, speed_knots=10.0)
    for position_id, device_id in (
        (14002, 1402),
        (14003, 1403),
        (14004, 1404),
        (14005, 1405),
    ):
        await _ingest(
            position_id=position_id,
            traccar_device_id=device_id,
            fix_time=t0,
            speed_knots=0.0,
            ignition=False,
            motion=False,
        )
    unassign = await client.post(
        f"/api/v1/devices/{device_3['id']}/unassign", headers=headers_a
    )
    assert unassign.status_code == 204, unassign.text
    deactivate = await client.post(
        f"/api/v1/companies/{company_c['id']}/deactivate", headers=platform_headers
    )
    assert deactivate.status_code == 200, deactivate.text

    def count(tenant_id: str, rule_id: str, vehicle_id: str) -> int:
        return _alert_counts().get((tenant_id, rule_id, vehicle_id), 0)

    # V1 stops at t0+60: stopped_since is the fix time.
    stop_v1 = t0 + timedelta(seconds=60)
    await _ingest(
        position_id=14006,
        traccar_device_id=1401,
        fix_time=stop_v1,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )
    assert fetch_one(
        "SELECT status, stopped_since FROM current_positions WHERE device_id = %s",
        (uuid.UUID(device_1["id"]),),
    ) == ("stopped", stop_v1)

    # t0+2min: only company B's 1-minute rule fires (at t0+1min).
    created = await evaluate_stoppage_alerts(now=t0 + timedelta(minutes=2))
    assert created == 1
    assert count(company_a["id"], v1_rule["id"], vehicle_1["id"]) == 0
    assert count(company_a["id"], global_rule["id"], vehicle_2["id"]) == 0
    assert count(company_a["id"], inactive_rule["id"], vehicle_2["id"]) == 0
    assert count(company_b["id"], b_rule["id"], vehicle_b["id"]) == 1
    assert count(company_c["id"], c_rule["id"], vehicle_c["id"]) == 0

    # t0+3min: V1's scoped 2-minute rule fires (stop_v1 + 2 min). A repeat
    # scan creates nothing even though the rule cooldown is 0.
    assert await evaluate_stoppage_alerts(now=t0 + timedelta(minutes=3)) == 1
    assert count(company_a["id"], v1_rule["id"], vehicle_1["id"]) == 1
    assert count(company_a["id"], global_rule["id"], vehicle_1["id"]) == 0
    assert await evaluate_stoppage_alerts(now=t0 + timedelta(minutes=3)) == 0

    # Another stopped fix keeps the original stopped_since.
    await _ingest(
        position_id=14007,
        traccar_device_id=1401,
        fix_time=t0 + timedelta(minutes=4),
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )
    assert fetch_one(
        "SELECT status, stopped_since FROM current_positions WHERE device_id = %s",
        (uuid.UUID(device_1["id"]),),
    ) == ("stopped", stop_v1)

    # t0+5min: global 5-minute rule fires for V2 (stopped since t0).
    assert await evaluate_stoppage_alerts(now=t0 + timedelta(minutes=5)) == 1
    assert count(company_a["id"], global_rule["id"], vehicle_2["id"]) == 1
    assert count(company_a["id"], global_rule["id"], vehicle_1["id"]) == 0
    # t0+6min: global rule fires for V1 (stop_v1 + 5 min), once.
    assert await evaluate_stoppage_alerts(now=t0 + timedelta(minutes=6)) == 1
    assert count(company_a["id"], global_rule["id"], vehicle_1["id"]) == 1
    assert await evaluate_stoppage_alerts(now=t0 + timedelta(minutes=6)) == 0
    assert fetch_one(
        "SELECT count(*) FROM alerts WHERE rule_id IN (%s, %s)",
        (uuid.UUID(inactive_rule["id"]), uuid.UUID(c_rule["id"])),
    ) == (0,)

    # V1 moves at t0+10min: stopped_since clears and no alert is created.
    await _ingest(
        position_id=14008,
        traccar_device_id=1401,
        fix_time=t0 + timedelta(minutes=10),
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    assert fetch_one(
        "SELECT status, stopped_since FROM current_positions WHERE device_id = %s",
        (uuid.UUID(device_1["id"]),),
    ) == ("moving", None)
    assert await evaluate_stoppage_alerts(now=t0 + timedelta(minutes=20)) == 0

    # New stop episode at t0+30min: the scoped rule fires again at t0+32min.
    restop = t0 + timedelta(minutes=30)
    await _ingest(
        position_id=14009,
        traccar_device_id=1401,
        fix_time=restop,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )
    assert await evaluate_stoppage_alerts(now=t0 + timedelta(minutes=32)) == 1
    assert count(company_a["id"], v1_rule["id"], vehicle_1["id"]) == 2
    # The global candidate at t0+35min is inside its 3600 s cooldown.
    assert await evaluate_stoppage_alerts(now=t0 + timedelta(minutes=36)) == 0
    assert count(company_a["id"], global_rule["id"], vehicle_1["id"]) == 1

    listed = await client.get(
        "/api/v1/alerts",
        params={
            "type": "unusual_stoppage",
            "vehicle_id": vehicle_1["id"],
            "page_size": 100,
        },
        headers=headers_a,
    )
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert body["total"] == 3
    scoped = next(
        row
        for row in body["items"]
        if row["rule_id"] == v1_rule["id"]
        and parse_dt(row["occurred_at"]) == t0 + timedelta(minutes=3)
    )
    assert scoped["alert_type"] == "unusual_stoppage"
    assert scoped["severity"] == "low"
    assert scoped["status"] == "open"
    assert scoped["vehicle_id"] == vehicle_1["id"]
    assert scoped["registration_number"] == "KA01ST4001"
    assert scoped["device_id"] == device_1["id"]
    assert scoped["position_id"] is None
    assert scoped["trip_id"] is None
    assert scoped["message"] == "Vehicle has been stopped for at least 2 minutes."
    assert scoped["details"] == {
        "stoppage_minutes": 2,
        "stopped_since": iso(stop_v1),
    }
    # Every stoppage alert (4 for A, 1 for B) has a pending in-app notification.
    assert fetch_one(
        "SELECT count(*) FROM notifications WHERE tenant_id = %s "
        "AND channel = 'in_app' AND status = 'pending'",
        (uuid.UUID(company_a["id"]),),
    ) == (4,)
    assert fetch_one(
        "SELECT count(*) FROM notifications WHERE tenant_id = %s",
        (uuid.UUID(company_b["id"]),),
    ) == (1,)

    # The worker lookup lists only active companies with an active stoppage
    # rule, and the app role can call it without tenant context.
    with app_connection() as conn:
        rows = conn.execute(
            "SELECT tenant_id FROM app_list_stoppage_rule_tenants()"
        ).fetchall()
    assert set(row[0] for row in rows) == {
        uuid.UUID(company_a["id"]),
        uuid.UUID(company_b["id"]),
    }
    functions = fetch_all(
        "SELECT prosecdef, proconfig, proacl::text "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' AND proname = 'app_list_stoppage_rule_tenants'"
    )
    assert len(functions) == 1
    secdef, config, acl = functions[0]
    assert secdef is True
    assert config is not None and any("search_path" in item for item in config)
    acl_entries = (acl or "{}").strip("{}").split(",")
    assert all(not entry.startswith("=") for entry in acl_entries)
    assert any(entry.startswith("sajo_vts_app=X/") for entry in acl_entries)


async def test_ignition_and_power_transition_alerts_from_ingested_positions(
    client, platform_admin
):
    company_a, session_a = await _company(
        client, platform_admin, email="ignition-a@co.in", name="Ignition A"
    )
    token_a = session_a["access_token"]
    headers_a = bearer(token_a)
    company_b, session_b = await _company(
        client, platform_admin, email="ignition-b@co.in", name="Ignition B"
    )
    token_b = session_b["access_token"]
    headers_b = bearer(token_b)

    vehicle_1, device_1 = await _vehicle_device(
        client, token_a, registration="KA01IG5001", imei="781111111111111", traccar_device_id=1501
    )
    vehicle_2, device_2 = await _vehicle_device(
        client, token_a, registration="KA01IG5002", imei="782222222222222", traccar_device_id=1502
    )
    await _assign(client, token_a, device_1["id"], vehicle_1["id"])
    await _assign(client, token_a, device_2["id"], vehicle_2["id"])
    vehicle_b, device_b = await _vehicle_device(
        client, token_b, registration="KA01IB5003", imei="783333333333333", traccar_device_id=1503
    )
    await _assign(client, token_b, device_b["id"], vehicle_b["id"])

    ignition_on_rule = await _create_rule(
        client,
        headers_a,
        name="A ignition on",
        alert_type="ignition_on",
        severity="high",
        cooldown_seconds=0,
    )
    ignition_off_rule = await _create_rule(
        client,
        headers_a,
        name="A ignition off",
        alert_type="ignition_off",
        severity="high",
        cooldown_seconds=3600,
    )
    power_rule = await _create_rule(
        client,
        headers_a,
        name="A power disconnect",
        alert_type="power_disconnect",
        severity="critical",
        cooldown_seconds=0,
    )
    v2_ignition_off_rule = await _create_rule(
        client,
        headers_a,
        name="V2 ignition off",
        alert_type="ignition_off",
        severity="low",
        vehicle_id=vehicle_2["id"],
        cooldown_seconds=0,
    )
    inactive_rule = await _create_rule(
        client,
        headers_a,
        name="Inactive ignition on",
        alert_type="ignition_on",
        cooldown_seconds=0,
        is_active=False,
    )
    b_ignition_on_rule = await _create_rule(
        client,
        bearer(token_b),
        name="B ignition on",
        alert_type="ignition_on",
        cooldown_seconds=0,
    )

    def count(tenant_id: str, rule_id: str, vehicle_id: str) -> int:
        return _alert_counts().get((tenant_id, rule_id, vehicle_id), 0)

    t0 = NOW

    async def v1_fix(position_id, offset_seconds, *, ignition, power):
        moving = ignition
        await _ingest(
            position_id=position_id,
            traccar_device_id=1501,
            fix_time=t0 + timedelta(seconds=offset_seconds),
            speed_knots=10.0 if moving else 0.0,
            ignition=ignition,
            motion=moving,
            power=power,
        )

    # The first fix has no previous state, so it never creates an alert.
    await v1_fix(15001, 0, ignition=True, power=True)
    assert _alert_counts() == {}
    # A repeated state does not alert either.
    await v1_fix(15002, 10, ignition=True, power=True)
    assert _alert_counts() == {}

    # Ignition off at t0+20 creates one ignition_off alert.
    await v1_fix(15003, 20, ignition=False, power=True)
    assert count(company_a["id"], ignition_off_rule["id"], vehicle_1["id"]) == 1
    await v1_fix(15004, 30, ignition=False, power=True)
    assert count(company_a["id"], ignition_off_rule["id"], vehicle_1["id"]) == 1

    # Ignition on at t0+3600 fires ignition_on. Ignition off exactly 3600 s
    # after the first ignition_off alert (t0+20) is still in cooldown.
    await v1_fix(15005, 3600, ignition=True, power=True)
    assert count(company_a["id"], ignition_on_rule["id"], vehicle_1["id"]) == 1
    await v1_fix(15006, 3620, ignition=False, power=True)
    assert count(company_a["id"], ignition_off_rule["id"], vehicle_1["id"]) == 1

    # After the cooldown passes, a new off transition alerts again.
    await v1_fix(15007, 3630, ignition=True, power=True)
    assert count(company_a["id"], ignition_on_rule["id"], vehicle_1["id"]) == 2
    await v1_fix(15008, 3640, ignition=False, power=True)
    assert count(company_a["id"], ignition_off_rule["id"], vehicle_1["id"]) == 2

    # Power disconnect fires once per transition and again after restore.
    await v1_fix(15009, 3645, ignition=True, power=True)
    await v1_fix(15010, 3650, ignition=True, power=False)
    assert count(company_a["id"], power_rule["id"], vehicle_1["id"]) == 1
    await v1_fix(15011, 3660, ignition=True, power=False)
    assert count(company_a["id"], power_rule["id"], vehicle_1["id"]) == 1
    await v1_fix(15012, 3670, ignition=True, power=True)
    await v1_fix(15013, 3680, ignition=True, power=False)
    assert count(company_a["id"], power_rule["id"], vehicle_1["id"]) == 2

    # V2: the scoped ignition_off rule has cooldown 0, the global rule has
    # 3600 s. Both fire on the first off transition; only the scoped rule fires
    # on a later off transition inside the global cooldown.
    async def v2_fix(position_id, offset_seconds, *, ignition):
        await _ingest(
            position_id=position_id,
            traccar_device_id=1502,
            fix_time=t0 + timedelta(seconds=offset_seconds),
            speed_knots=10.0 if ignition else 0.0,
            ignition=ignition,
            motion=ignition,
            power=True,
        )

    # A fix without ignition/power values leaves the previous state unknown, so
    # the first reported True does not create an ignition_on alert for V2.
    bare = await ingest_traccar_position(
        {
            "id": 15022,
            "deviceId": 1502,
            "fixTime": iso(t0 - timedelta(seconds=20)),
            "latitude": 12.9716,
            "longitude": 77.5946,
            "speed": 0.0,
            "attributes": {},
        },
        now=t0 - timedelta(seconds=19),
    )
    assert bare.status == "ingested"
    assert count(company_a["id"], ignition_on_rule["id"], vehicle_2["id"]) == 0
    await v2_fix(15014, 0, ignition=True)
    assert count(company_a["id"], ignition_on_rule["id"], vehicle_2["id"]) == 0
    await v2_fix(15015, 10, ignition=False)
    assert count(company_a["id"], ignition_off_rule["id"], vehicle_2["id"]) == 1
    assert count(company_a["id"], v2_ignition_off_rule["id"], vehicle_2["id"]) == 1
    await v2_fix(15016, 20, ignition=True)
    assert count(company_a["id"], ignition_on_rule["id"], vehicle_2["id"]) == 1
    await v2_fix(15017, 30, ignition=False)
    assert count(company_a["id"], ignition_off_rule["id"], vehicle_2["id"]) == 1
    assert count(company_a["id"], v2_ignition_off_rule["id"], vehicle_2["id"]) == 2
    assert count(company_a["id"], inactive_rule["id"], vehicle_2["id"]) == 0

    # An unassigned device and an older fix never create transition alerts.
    unassign = await client.post(
        f"/api/v1/devices/{device_2['id']}/unassign", headers=headers_a
    )
    assert unassign.status_code == 204, unassign.text
    await v2_fix(15018, 40, ignition=True)
    assert count(company_a["id"], ignition_on_rule["id"], vehicle_2["id"]) == 1
    older = await ingest_traccar_position(
        _payload(
            position_id=15019,
            traccar_device_id=1501,
            fix_time=t0 + timedelta(seconds=3675),
            speed_knots=0.0,
            ignition=False,
            motion=False,
            power=False,
        ),
        now=t0 + timedelta(seconds=3700),
    )
    assert older.status == "ingested"
    assert older.current_updated is False
    assert count(company_a["id"], ignition_off_rule["id"], vehicle_1["id"]) == 2
    assert count(company_a["id"], power_rule["id"], vehicle_1["id"]) == 2

    # Company B alerts only for its own vehicle.
    await _ingest(
        position_id=15020,
        traccar_device_id=1503,
        fix_time=t0,
        speed_knots=0.0,
        ignition=False,
        motion=False,
    )
    await _ingest(
        position_id=15021,
        traccar_device_id=1503,
        fix_time=t0 + timedelta(seconds=10),
        speed_knots=10.0,
        ignition=True,
        motion=True,
    )
    assert count(company_b["id"], b_ignition_on_rule["id"], vehicle_b["id"]) == 1
    b_alerts = await client.get("/api/v1/alerts", headers=headers_b)
    assert b_alerts.status_code == 200
    assert b_alerts.json()["total"] == 1

    # Alert payload for one transition alert.
    listed = await client.get(
        "/api/v1/alerts",
        params={"type": "ignition_off", "vehicle_id": vehicle_1["id"], "page_size": 100},
        headers=headers_a,
    )
    assert listed.status_code == 200, listed.text
    items = listed.json()["items"]
    first = next(
        row
        for row in items
        if row["rule_id"] == ignition_off_rule["id"]
        and parse_dt(row["occurred_at"]) == t0 + timedelta(seconds=20)
    )
    assert first["alert_type"] == "ignition_off"
    assert first["severity"] == "high"
    assert first["status"] == "open"
    assert first["vehicle_id"] == vehicle_1["id"]
    assert first["registration_number"] == "KA01IG5001"
    assert first["device_id"] == device_1["id"]
    assert first["position_id"] is not None
    assert first["message"] == "Ignition turned off."
    assert first["details"] == {"ignition": False}

    power_listed = await client.get(
        "/api/v1/alerts",
        params={"type": "power_disconnect", "vehicle_id": vehicle_1["id"]},
        headers=headers_a,
    )
    assert power_listed.status_code == 200, power_listed.text
    assert power_listed.json()["total"] == 2
    power_alert = next(
        row
        for row in power_listed.json()["items"]
        if parse_dt(row["occurred_at"]) == t0 + timedelta(seconds=3650)
    )
    assert power_alert["message"] == "External power disconnected."
    assert power_alert["details"] == {"external_power": False}
    assert power_alert["severity"] == "critical"


async def test_emergency_alerts_from_sos_ingested_positions(client, platform_admin):
    company, session = await _company(
        client, platform_admin, email="emergency-a@co.in", name="Emergency A"
    )
    token = session["access_token"]
    headers = bearer(token)

    vehicle, device = await _vehicle_device(
        client, token, registration="KA01EM5001", imei="791111111111111", traccar_device_id=1601
    )
    await _assign(client, token, device["id"], vehicle["id"])

    emergency_rule = await _create_rule(
        client,
        headers,
        name="A emergency",
        alert_type="emergency",
        severity="critical",
        cooldown_seconds=0,
    )
    inactive_rule = await _create_rule(
        client,
        headers,
        name="Inactive emergency",
        alert_type="emergency",
        cooldown_seconds=0,
        is_active=False,
    )

    t0 = NOW

    # A normal fix creates no emergency alert.
    await _ingest(
        position_id=16001,
        traccar_device_id=1601,
        fix_time=t0,
        speed_knots=10.0,
    )
    assert _alert_counts() == {}

    # An SOS alarm creates one emergency alert.
    await _ingest(
        position_id=16002,
        traccar_device_id=1601,
        fix_time=t0 + timedelta(seconds=10),
        speed_knots=10.0,
        alarm="sos",
    )
    assert _alert_counts().get(
        (company["id"], emergency_rule["id"], vehicle["id"]), 0
    ) == 1

    # The emergency flag and sos flag also trigger emergency alerts.
    await _ingest(
        position_id=16003,
        traccar_device_id=1601,
        fix_time=t0 + timedelta(seconds=20),
        speed_knots=10.0,
        emergency=True,
    )
    await _ingest(
        position_id=16004,
        traccar_device_id=1601,
        fix_time=t0 + timedelta(seconds=30),
        speed_knots=10.0,
        sos=True,
    )
    assert _alert_counts().get(
        (company["id"], emergency_rule["id"], vehicle["id"]), 0
    ) == 3

    alerts = await client.get(
        "/api/v1/alerts",
        params={"type": "emergency", "vehicle_id": vehicle["id"]},
        headers=headers,
    )
    assert alerts.status_code == 200, alerts.text
    assert alerts.json()["total"] == 3
    first = next(
        row for row in alerts.json()["items"] if row["details"] == {"emergency": True}
    )
    assert first["message"] == "Emergency alert reported by the device."
    assert first["severity"] == "critical"


async def test_device_online_alerts_from_ingested_positions(client, platform_admin):
    company, session = await _company(
        client, platform_admin, email="device-online-a@co.in", name="Device Online A"
    )
    token = session["access_token"]
    headers = bearer(token)

    vehicle, device = await _vehicle_device(
        client, token, registration="KA01DO5001", imei="792111111111111", traccar_device_id=1701
    )
    await _assign(client, token, device["id"], vehicle["id"])

    device_online_rule = await _create_rule(
        client,
        headers,
        name="A device online",
        alert_type="device_online",
        severity="high",
        cooldown_seconds=0,
    )
    inactive_rule = await _create_rule(
        client,
        headers,
        name="Inactive device online",
        alert_type="device_online",
        cooldown_seconds=0,
        is_active=False,
    )

    t0 = NOW

    # A normal fix creates no device-online alert.
    await _ingest(
        position_id=17001,
        traccar_device_id=1701,
        fix_time=t0,
        speed_knots=10.0,
    )
    assert _alert_counts() == {}

    # An alarm reporting the device is back online creates one alert.
    await _ingest(
        position_id=17002,
        traccar_device_id=1701,
        fix_time=t0 + timedelta(seconds=10),
        speed_knots=10.0,
        alarm="deviceOnline",
    )
    assert _alert_counts().get(
        (company["id"], device_online_rule["id"], vehicle["id"]), 0
    ) == 1

    # The device_online flag also triggers an alert.
    await _ingest(
        position_id=17003,
        traccar_device_id=1701,
        fix_time=t0 + timedelta(seconds=20),
        speed_knots=10.0,
        device_online=True,
    )
    # The deviceOnline flag also triggers an alert.
    await _ingest(
        position_id=17004,
        traccar_device_id=1701,
        fix_time=t0 + timedelta(seconds=30),
        speed_knots=10.0,
        deviceOnline=True,
    )
    # The online flag also triggers an alert.
    await _ingest(
        position_id=17005,
        traccar_device_id=1701,
        fix_time=t0 + timedelta(seconds=40),
        speed_knots=10.0,
        online=True,
    )
    # The device_online and online alarm aliases also trigger alerts.
    await _ingest(
        position_id=17006,
        traccar_device_id=1701,
        fix_time=t0 + timedelta(seconds=50),
        speed_knots=10.0,
        alarm="device_online",
    )
    await _ingest(
        position_id=17007,
        traccar_device_id=1701,
        fix_time=t0 + timedelta(seconds=60),
        speed_knots=10.0,
        alarm="online",
    )
    assert _alert_counts().get(
        (company["id"], device_online_rule["id"], vehicle["id"]), 0
    ) == 6

    alerts = await client.get(
        "/api/v1/alerts",
        params={"type": "device_online", "vehicle_id": vehicle["id"]},
        headers=headers,
    )
    assert alerts.status_code == 200, alerts.text
    assert alerts.json()["total"] == 6
    first = next(
        row for row in alerts.json()["items"] if row["details"] == {"device_online": True}
    )
    assert first["message"] == "Device is back online."
    assert first["severity"] == "high"
