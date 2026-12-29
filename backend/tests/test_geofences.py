"""Geofence CRUD and alert evaluation tests."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import psycopg

from app.services.ingestion_service import ingest_traccar_position
from tests.db_utils import fetch_all, fetch_one, owner_dsn
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok, register_device

NOW = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


async def _company(client, platform_admin, *, email: str, name: str):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name=name, admin_email=email
    )
    session = await login_ok(client, email)
    return company, session


async def _vehicle_device(client, token, *, registration, imei, traccar_device_id):
    vehicle = await create_vehicle(client, token, registration_number=registration)
    device = await register_device(client, token, imei=imei)
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE gps_devices SET traccar_device_id = %s WHERE id = %s",
            (traccar_device_id, uuid.UUID(device["id"])),
        )
    return vehicle, device


async def _assign(client, token, device_id, vehicle_id):
    response = await client.post(
        f"/api/v1/devices/{device_id}/assign",
        json={"vehicle_id": vehicle_id},
        headers=bearer(token),
    )
    assert response.status_code == 200, response.text


async def _create_rule(client, headers, **payload):
    response = await client.post("/api/v1/alerts/rules", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def test_geofence_crud(client, platform_admin):
    company, session = await _company(
        client, platform_admin, email="geo-crud@co.in", name="Geo CRUD"
    )
    token = session["access_token"]
    headers = bearer(token)

    payload = {
        "name": "HQ Zone",
        "shape_type": "circle",
        "center_latitude": 12.97,
        "center_longitude": 77.59,
        "radius_m": 500,
        "is_active": True,
    }
    create = await client.post("/api/v1/geofences", json=payload, headers=headers)
    assert create.status_code == 201, create.text
    geofence = create.json()
    assert geofence["name"] == "HQ Zone"

    listed = await client.get("/api/v1/geofences", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    fetched = await client.get(f"/api/v1/geofences/{geofence['id']}", headers=headers)
    assert fetched.status_code == 200

    updated = await client.patch(
        f"/api/v1/geofences/{geofence['id']}",
        json={"name": "HQ Zone 2", "radius_m": 750},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "HQ Zone 2"
    assert updated.json()["radius_m"] == 750

    deleted = await client.delete(f"/api/v1/geofences/{geofence['id']}", headers=headers)
    assert deleted.status_code == 204

    missing = await client.get(f"/api/v1/geofences/{geofence['id']}", headers=headers)
    assert missing.status_code == 404


async def test_geofence_entry_and_exit_alerts_from_ingested_positions(client, platform_admin):
    company, session = await _company(
        client, platform_admin, email="geo-alert@co.in", name="Geo Alert"
    )
    token = session["access_token"]
    headers = bearer(token)

    vehicle, device = await _vehicle_device(
        client, token, registration="KA01GE1001", imei="811111111111111", traccar_device_id=1701
    )
    await _assign(client, token, device["id"], vehicle["id"])

    entry_rule = await _create_rule(
        client,
        headers,
        name="Geo entry",
        alert_type="geofence_entry",
        severity="high",
        cooldown_seconds=0,
    )
    exit_rule = await _create_rule(
        client,
        headers,
        name="Geo exit",
        alert_type="geofence_exit",
        severity="medium",
        cooldown_seconds=0,
    )

    # Circle centered on the normal fix location.
    geofence_payload = {
        "name": "Center Zone",
        "shape_type": "circle",
        "center_latitude": 12.9716,
        "center_longitude": 77.5946,
        "radius_m": 100,
        "is_active": True,
    }
    gf = await client.post("/api/v1/geofences", json=geofence_payload, headers=headers)
    assert gf.status_code == 201, gf.text

    t0 = NOW

    # First fix inside the zone: entry alert.
    inside_payload = {
        "id": 17001,
        "deviceId": 1701,
        "fixTime": iso(t0),
        "latitude": 12.9716,
        "longitude": 77.5946,
        "speed": 10.0,
        "attributes": {"ignition": True, "motion": True, "power": True},
    }
    result = await ingest_traccar_position(inside_payload, now=t0 + timedelta(seconds=1))
    assert result.status == "ingested"

    counts = fetch_all(
        "SELECT rule_id, count(*) FROM alerts WHERE tenant_id = %s AND vehicle_id = %s GROUP BY rule_id",
        (uuid.UUID(company["id"]), uuid.UUID(vehicle["id"])),
    )
    count_map = {str(row[0]): int(row[1]) for row in counts}
    assert count_map.get(entry_rule["id"], 0) == 1
    assert count_map.get(exit_rule["id"], 0) == 0

    # Second fix outside the zone: exit alert.
    t1 = t0 + timedelta(seconds=30)
    outside_payload = {
        "id": 17002,
        "deviceId": 1701,
        "fixTime": iso(t1),
        "latitude": 13.1,
        "longitude": 77.6,
        "speed": 10.0,
        "attributes": {"ignition": True, "motion": True, "power": True},
    }
    result2 = await ingest_traccar_position(outside_payload, now=t1 + timedelta(seconds=1))
    assert result2.status == "ingested"

    counts2 = fetch_all(
        "SELECT rule_id, count(*) FROM alerts WHERE tenant_id = %s AND vehicle_id = %s GROUP BY rule_id",
        (uuid.UUID(company["id"]), uuid.UUID(vehicle["id"])),
    )
    count_map2 = {str(row[0]): int(row[1]) for row in counts2}
    assert count_map2.get(entry_rule["id"], 0) == 1
    assert count_map2.get(exit_rule["id"], 0) == 1

async def test_polygon_geofence_crud(client, platform_admin):
    company, session = await _company(
        client, platform_admin, email="geo-poly@co.in", name="Geo Poly"
    )
    token = session["access_token"]
    headers = bearer(token)

    polygon = [[12.97, 77.59], [12.98, 77.59], [12.98, 77.60], [12.97, 77.60]]
    payload = {
        "name": "Polygon Zone",
        "shape_type": "polygon",
        "polygon": polygon,
        "is_active": True,
    }
    create = await client.post("/api/v1/geofences", json=payload, headers=headers)
    assert create.status_code == 201, create.text
    geofence = create.json()
    assert geofence["shape_type"] == "polygon"
    assert geofence["polygon"] == polygon
    assert geofence["center_latitude"] is None
    assert geofence["center_longitude"] is None
    assert geofence["radius_m"] is None

    listed = await client.get("/api/v1/geofences", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    fetched = await client.get(f"/api/v1/geofences/{geofence['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["polygon"] == polygon

    new_polygon = [[12.97, 77.59], [12.99, 77.59], [12.99, 77.61], [12.97, 77.61]]
    updated = await client.patch(
        f"/api/v1/geofences/{geofence['id']}",
        json={"name": "Polygon Zone 2", "polygon": new_polygon},
        headers=headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["name"] == "Polygon Zone 2"
    assert updated.json()["polygon"] == new_polygon

    deleted = await client.delete(f"/api/v1/geofences/{geofence['id']}", headers=headers)
    assert deleted.status_code == 204

    missing = await client.get(f"/api/v1/geofences/{geofence['id']}", headers=headers)
    assert missing.status_code == 404


async def test_geofence_shape_validation(client, platform_admin):
    company, session = await _company(
        client, platform_admin, email="geo-val@co.in", name="Geo Val"
    )
    token = session["access_token"]
    headers = bearer(token)

    for payload in (
        {"name": "C1", "shape_type": "circle", "center_longitude": 77.59, "radius_m": 100},
        {"name": "C2", "shape_type": "circle", "center_latitude": 12.97, "radius_m": 100},
        {"name": "C3", "shape_type": "circle", "center_latitude": 12.97, "center_longitude": 77.59},
        {"name": "C4", "shape_type": "circle"},
    ):
        r = await client.post("/api/v1/geofences", json=payload, headers=headers)
        assert r.status_code == 422, (payload, r.text)
        assert r.json()["error"]["code"] == "validation_error"

    for payload in (
        {"name": "P1", "shape_type": "polygon"},
        {"name": "P2", "shape_type": "polygon", "polygon": [[1.0, 2.0], [3.0, 4.0]]},
        {"name": "P3", "shape_type": "polygon", "polygon": [[1.0, 2.0], [3.0, 4.0], "bad"]},
        {"name": "P4", "shape_type": "polygon", "polygon": [[1.0, 2.0], [3.0, 4.0], [5.0]]},
    ):
        r = await client.post("/api/v1/geofences", json=payload, headers=headers)
        assert r.status_code == 422, (payload, r.text)
        assert r.json()["error"]["code"] == "validation_error"

    r = await client.post(
        "/api/v1/geofences", json={"name": "X", "shape_type": "square"}, headers=headers
    )
    assert r.status_code == 422

    created = await client.post(
        "/api/v1/geofences",
        json={
            "name": "Valid Circle",
            "shape_type": "circle",
            "center_latitude": 12.97,
            "center_longitude": 77.59,
            "radius_m": 100,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    gid = created.json()["id"]

    r = await client.patch(
        f"/api/v1/geofences/{gid}", json={"shape_type": "circle"}, headers=headers
    )
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == "validation_error"

    p = await client.patch(
        f"/api/v1/geofences/{gid}",
        json={"shape_type": "polygon", "polygon": [[12.97, 77.59], [12.98, 77.59], [12.98, 77.60]]},
        headers=headers,
    )
    assert p.status_code == 200, p.text
    assert p.json()["shape_type"] == "polygon"


async def test_overlapping_geofences_each_create_own_alerts(client, platform_admin):
    company, session = await _company(
        client, platform_admin, email="geo-overlap@co.in", name="Geo Overlap"
    )
    token = session["access_token"]
    headers = bearer(token)

    vehicle, device = await _vehicle_device(
        client, token, registration="KA01GE3001", imei="833333333333333", traccar_device_id=1901
    )
    await _assign(client, token, device["id"], vehicle["id"])

    entry_rule = await _create_rule(
        client,
        headers,
        name="Geo entry",
        alert_type="geofence_entry",
        severity="high",
        cooldown_seconds=300,
        vehicle_id=vehicle["id"],
    )
    exit_rule = await _create_rule(
        client,
        headers,
        name="Geo exit",
        alert_type="geofence_exit",
        severity="medium",
        cooldown_seconds=300,
        vehicle_id=vehicle["id"],
    )

    geofence_ids = []
    for name, center_lat, center_lon in (
        ("Overlap A", 12.9716, 77.5946),
        ("Overlap B", 12.9720, 77.5950),
    ):
        gf = await client.post(
            "/api/v1/geofences",
            json={
                "name": name,
                "shape_type": "circle",
                "center_latitude": center_lat,
                "center_longitude": center_lon,
                "radius_m": 1000,
                "is_active": True,
            },
            headers=headers,
        )
        assert gf.status_code == 201, gf.text
        geofence_ids.append(gf.json()["id"])

    async def ingest(position_id: int, moment: datetime, latitude: float, longitude: float):
        result = await ingest_traccar_position(
            {
                "id": position_id,
                "deviceId": 1901,
                "fixTime": iso(moment),
                "latitude": latitude,
                "longitude": longitude,
                "speed": 10.0,
                "attributes": {"ignition": True, "motion": True, "power": True},
            },
            now=moment + timedelta(seconds=1),
        )
        assert result.status == "ingested"

    def alerts_for(alert_type: str) -> list[dict]:
        return fetch_all(
            "SELECT rule_id, details FROM alerts "
            "WHERE tenant_id = %s AND vehicle_id = %s AND alert_type = %s",
            (uuid.UUID(company["id"]), uuid.UUID(vehicle["id"]), alert_type),
        )

    t0 = NOW
    # One fix inside both overlapping geofences: one entry alert per geofence.
    await ingest(19001, t0, 12.9716, 77.5946)
    entry_rows = alerts_for("geofence_entry")
    assert len(entry_rows) == 2
    assert {str(row[0]) for row in entry_rows} == {entry_rule["id"]}
    assert {row[1]["geofence_id"] for row in entry_rows} == set(geofence_ids)

    t1 = t0 + timedelta(seconds=30)
    # One fix outside both: one exit alert per geofence.
    await ingest(19002, t1, 13.2, 77.8)
    exit_rows = alerts_for("geofence_exit")
    assert len(exit_rows) == 2
    assert {str(row[0]) for row in exit_rows} == {exit_rule["id"]}
    assert {row[1]["geofence_id"] for row in exit_rows} == set(geofence_ids)

    # Re-entering inside the cooldown window is suppressed for each geofence.
    await ingest(19003, t1 + timedelta(seconds=30), 12.9716, 77.5946)
    assert len(alerts_for("geofence_entry")) == 2
    assert len(alerts_for("geofence_exit")) == 2


async def test_scoped_rule_only_alerts_for_chosen_geofence(client, platform_admin):
    company, session = await _company(
        client, platform_admin, email="geo-scope@co.in", name="Geo Scope"
    )
    token = session["access_token"]
    headers = bearer(token)

    vehicle, device = await _vehicle_device(
        client, token, registration="KA01GE4001", imei="844444444444444", traccar_device_id=2001
    )
    await _assign(client, token, device["id"], vehicle["id"])

    geofence_ids = []
    for name, center_lat, center_lon in (
        ("Scoped A", 12.9716, 77.5946),
        ("Scoped B", 12.9720, 77.5950),
    ):
        gf = await client.post(
            "/api/v1/geofences",
            json={
                "name": name,
                "shape_type": "circle",
                "center_latitude": center_lat,
                "center_longitude": center_lon,
                "radius_m": 1000,
                "is_active": True,
            },
            headers=headers,
        )
        assert gf.status_code == 201, gf.text
        geofence_ids.append(gf.json()["id"])

    chosen = geofence_ids[0]
    await _create_rule(
        client,
        headers,
        name="Scoped entry",
        alert_type="geofence_entry",
        severity="high",
        cooldown_seconds=0,
        vehicle_id=vehicle["id"],
        geofence_ids=[chosen],
    )
    await _create_rule(
        client,
        headers,
        name="Scoped exit",
        alert_type="geofence_exit",
        severity="medium",
        cooldown_seconds=0,
        vehicle_id=vehicle["id"],
        geofence_ids=[chosen],
    )

    async def ingest(position_id: int, moment: datetime, latitude: float, longitude: float):
        result = await ingest_traccar_position(
            {
                "id": position_id,
                "deviceId": 2001,
                "fixTime": iso(moment),
                "latitude": latitude,
                "longitude": longitude,
                "speed": 10.0,
                "attributes": {"ignition": True, "motion": True, "power": True},
            },
            now=moment + timedelta(seconds=1),
        )
        assert result.status == "ingested"

    t0 = NOW
    await ingest(20001, t0, 12.9716, 77.5946)
    entries = fetch_all(
        "SELECT details FROM alerts WHERE tenant_id = %s AND vehicle_id = %s "
        "AND alert_type = 'geofence_entry'",
        (uuid.UUID(company["id"]), uuid.UUID(vehicle["id"])),
    )
    assert len(entries) == 1
    assert entries[0][0]["geofence_id"] == chosen

    t1 = t0 + timedelta(seconds=30)
    await ingest(20002, t1, 13.2, 77.8)
    exits = fetch_all(
        "SELECT details FROM alerts WHERE tenant_id = %s AND vehicle_id = %s "
        "AND alert_type = 'geofence_exit'",
        (uuid.UUID(company["id"]), uuid.UUID(vehicle["id"])),
    )
    assert len(exits) == 1
    assert exits[0][0]["geofence_id"] == chosen


async def test_archived_geofence_keeps_rule_scope_and_used_geofence_cannot_be_deleted(
    client, platform_admin
):
    company, session = await _company(
        client, platform_admin, email="geo-scope-state@co.in", name="Geo Scope State"
    )
    token = session["access_token"]
    headers = bearer(token)

    vehicle, device = await _vehicle_device(
        client, token, registration="KA01GE5001", imei="855555555555555", traccar_device_id=2101
    )
    await _assign(client, token, device["id"], vehicle["id"])

    created = await client.post(
        "/api/v1/geofences",
        json={
            "name": "Scope State Zone",
            "shape_type": "circle",
            "center_latitude": 12.9716,
            "center_longitude": 77.5946,
            "radius_m": 1000,
            "is_active": True,
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    geofence = created.json()
    rule = await _create_rule(
        client,
        headers,
        name="Scope state entry",
        alert_type="geofence_entry",
        severity="high",
        cooldown_seconds=0,
        vehicle_id=vehicle["id"],
        geofence_ids=[geofence["id"]],
    )

    archived = await client.patch(
        f"/api/v1/geofences/{geofence['id']}",
        json={"is_active": False},
        headers=headers,
    )
    assert archived.status_code == 200, archived.text
    archived_rule = await client.get(f"/api/v1/alerts/rules/{rule['id']}", headers=headers)
    assert archived_rule.status_code == 200
    body = archived_rule.json()
    assert body["geofence_ids"] == [geofence["id"]]
    assert body["geofence_names"] == ["Scope State Zone"]
    assert body["inactive_geofence_ids"] == [geofence["id"]]

    async def ingest(position_id: int, moment: datetime):
        result = await ingest_traccar_position(
            {
                "id": position_id,
                "deviceId": 2101,
                "fixTime": iso(moment),
                "latitude": 12.9716,
                "longitude": 77.5946,
                "speed": 10.0,
                "attributes": {"ignition": True, "motion": True, "power": True},
            },
            now=moment + timedelta(seconds=1),
        )
        assert result.status == "ingested"

    def entry_count() -> int:
        return fetch_one(
            "SELECT count(*) FROM alerts WHERE tenant_id = %s AND vehicle_id = %s "
            "AND alert_type = 'geofence_entry'",
            (uuid.UUID(company["id"]), uuid.UUID(vehicle["id"])),
        )[0]

    await ingest(21001, NOW)
    assert entry_count() == 0

    reactivated = await client.patch(
        f"/api/v1/geofences/{geofence['id']}",
        json={"is_active": True},
        headers=headers,
    )
    assert reactivated.status_code == 200, reactivated.text
    active_rule = await client.get(f"/api/v1/alerts/rules/{rule['id']}", headers=headers)
    assert active_rule.json()["inactive_geofence_ids"] == []

    await ingest(21002, NOW + timedelta(seconds=30))
    assert entry_count() == 1

    blocked = await client.delete(f"/api/v1/geofences/{geofence['id']}", headers=headers)
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"]["code"] == "geofence_in_use"
    assert blocked.json()["error"]["details"]["rule_names"] == ["Scope state entry"]

    cleared = await client.patch(
        f"/api/v1/alerts/rules/{rule['id']}",
        json={"geofence_ids": []},
        headers=headers,
    )
    assert cleared.status_code == 200, cleared.text
    deleted = await client.delete(f"/api/v1/geofences/{geofence['id']}", headers=headers)
    assert deleted.status_code == 204, deleted.text


async def test_geofence_delete_and_rule_scope_writes_are_serialized(
    client, platform_admin
):
    from app.core.db import apply_db_context, get_session_factory
    from app.core.request_meta import RequestMeta
    from app.repositories import alerts as alert_repo
    from app.schemas.alert import AlertRuleCreate
    from app.services import alert_service

    company, session = await _company(
        client, platform_admin, email="geo-lock@co.in", name="Geo Lock"
    )
    token = session["access_token"]
    headers = bearer(token)
    tenant_id = uuid.UUID(company["id"])
    actor_id = uuid.UUID(session["user"]["id"])
    meta = RequestMeta(ip_address="127.0.0.1", user_agent="test", request_id="geo-lock")

    async def create_zone(name: str) -> dict:
        response = await client.post(
            "/api/v1/geofences",
            json={
                "name": name,
                "shape_type": "circle",
                "center_latitude": 12.97,
                "center_longitude": 77.59,
                "radius_m": 500,
                "is_active": True,
            },
            headers=headers,
        )
        assert response.status_code == 201, response.text
        return response.json()

    zone_a = await create_zone("Lock Zone A")
    zone_b = await create_zone("Lock Zone B")
    factory = get_session_factory()

    # Rule create flushes and holds a row lock on the selected geofence until commit.
    async with factory() as lock_session:
        await apply_db_context(lock_session, tenant_id=tenant_id, user_id=actor_id)
        created = await alert_service.create_rule(
            lock_session,
            AlertRuleCreate(
                name="Concurrent create",
                alert_type="geofence_entry",
                severity="high",
                cooldown_seconds=0,
                geofence_ids=[zone_a["id"]],
            ),
            tenant_id=tenant_id,
            actor_user_id=actor_id,
            meta=meta,
        )
        delete_task = asyncio.create_task(
            client.delete(f"/api/v1/geofences/{zone_a['id']}", headers=headers)
        )
        await asyncio.sleep(0.25)
        assert not delete_task.done(), "geofence delete must wait for the rule create lock"
        await lock_session.commit()

    blocked = await delete_task
    assert blocked.status_code == 409, blocked.text
    assert blocked.json()["error"]["code"] == "geofence_in_use"
    assert blocked.json()["error"]["details"]["rule_names"] == ["Concurrent create"]

    # Rule edit also takes the row lock before replacing its geofence scope.
    async with factory() as lock_session:
        await apply_db_context(lock_session, tenant_id=tenant_id, user_id=actor_id)
        locked = await alert_repo.get_existing_geofence_ids(
            lock_session,
            tenant_id=tenant_id,
            geofence_ids=[uuid.UUID(zone_b["id"])],
            for_update=True,
        )
        assert locked == {uuid.UUID(zone_b["id"])}
        edit_task = asyncio.create_task(
            client.patch(
                f"/api/v1/alerts/rules/{created.id}",
                json={"geofence_ids": [zone_b["id"]]},
                headers=headers,
            )
        )
        await asyncio.sleep(0.25)
        assert not edit_task.done(), "rule edit must wait for the geofence row lock"
        await lock_session.rollback()

    edited = await edit_task
    assert edited.status_code == 200, edited.text
    assert edited.json()["geofence_ids"] == [zone_b["id"]]

    # Deleting the rule is visible at once, so the next geofence delete does not get a false 409.
    rule_deleted = await client.delete(
        f"/api/v1/alerts/rules/{created.id}", headers=headers
    )
    assert rule_deleted.status_code == 204, rule_deleted.text
    zone_deleted = await client.delete(
        f"/api/v1/geofences/{zone_b['id']}", headers=headers
    )
    assert zone_deleted.status_code == 204, zone_deleted.text


async def test_soft_deleted_geofence_is_hidden_from_rule_and_not_evaluated(
    client, platform_admin
):
    company, session = await _company(
        client, platform_admin, email="geo-scope-deleted@co.in", name="Geo Scope Deleted"
    )
    token = session["access_token"]
    headers = bearer(token)

    vehicle, device = await _vehicle_device(
        client, token, registration="KA01GE6001", imei="866666666666666", traccar_device_id=2201
    )
    await _assign(client, token, device["id"], vehicle["id"])

    async def create_geofence(name: str, lat: float, lon: float) -> dict:
        response = await client.post(
            "/api/v1/geofences",
            json={
                "name": name,
                "shape_type": "circle",
                "center_latitude": lat,
                "center_longitude": lon,
                "radius_m": 500,
                "is_active": True,
            },
            headers=headers,
        )
        assert response.status_code == 201, response.text
        return response.json()

    zone_a = await create_geofence("Deleted Zone", 12.9716, 77.5946)
    zone_b = await create_geofence("Live Zone", 13.0, 78.0)
    zone_c = await create_geofence("Other Zone", 14.0, 79.0)

    rule_both = await _create_rule(
        client,
        headers,
        name="Both zones entry",
        alert_type="geofence_entry",
        severity="high",
        cooldown_seconds=0,
        vehicle_id=vehicle["id"],
        geofence_ids=[zone_a["id"], zone_b["id"]],
    )
    rule_only_deleted = await _create_rule(
        client,
        headers,
        name="Deleted zone entry",
        alert_type="geofence_entry",
        severity="medium",
        cooldown_seconds=0,
        vehicle_id=vehicle["id"],
        geofence_ids=[zone_a["id"]],
    )

    # Simulate a stored scope row that still points at a soft-deleted geofence.
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE geofences SET deleted_at = now(), is_active = false WHERE id = %s",
            (uuid.UUID(zone_a["id"]),),
        )

    both = await client.get(f"/api/v1/alerts/rules/{rule_both['id']}", headers=headers)
    assert both.status_code == 200
    assert both.json()["geofence_ids"] == [zone_b["id"]]
    assert both.json()["geofence_names"] == ["Live Zone"]
    assert both.json()["inactive_geofence_ids"] == []
    assert both.json()["deleted_geofence_ids"] == [zone_a["id"]]

    only_deleted = await client.get(
        f"/api/v1/alerts/rules/{rule_only_deleted['id']}", headers=headers
    )
    assert only_deleted.status_code == 200
    assert only_deleted.json()["geofence_ids"] == []
    assert only_deleted.json()["geofence_names"] == []
    assert only_deleted.json()["deleted_geofence_ids"] == [zone_a["id"]]

    async def ingest(position_id: int, moment: datetime, latitude: float, longitude: float):
        result = await ingest_traccar_position(
            {
                "id": position_id,
                "deviceId": 2201,
                "fixTime": iso(moment),
                "latitude": latitude,
                "longitude": longitude,
                "speed": 10.0,
                "attributes": {"ignition": True, "motion": True, "power": True},
            },
            now=moment + timedelta(seconds=1),
        )
        assert result.status == "ingested"

    await ingest(22001, NOW, 13.0, 78.0)
    await ingest(22002, NOW + timedelta(seconds=30), 14.0, 79.0)

    rows = fetch_all(
        "SELECT rule_id, details->>'geofence_id' FROM alerts WHERE tenant_id = %s "
        "AND vehicle_id = %s AND alert_type = 'geofence_entry'",
        (uuid.UUID(company["id"]), uuid.UUID(vehicle["id"])),
    )
    assert rows == [(uuid.UUID(rule_both["id"]), zone_b["id"])]
    assert zone_c["id"] != zone_b["id"]
    assert all(row[0] != uuid.UUID(rule_only_deleted["id"]) for row in rows)


async def test_geofence_events_endpoint(client, platform_admin):
    company, session = await _company(
        client, platform_admin, email="geo-events@co.in", name="Geo Events"
    )
    token = session["access_token"]
    headers = bearer(token)

    vehicle, device = await _vehicle_device(
        client, token, registration="KA01GE2001", imei="822222222222222", traccar_device_id=1801
    )
    await _assign(client, token, device["id"], vehicle["id"])

    await _create_rule(
        client, headers, name="Geo entry", alert_type="geofence_entry", severity="high", cooldown_seconds=0
    )
    await _create_rule(
        client, headers, name="Geo exit", alert_type="geofence_exit", severity="medium", cooldown_seconds=0
    )

    geofence_payload = {
        "name": "Center Zone",
        "shape_type": "circle",
        "center_latitude": 12.9716,
        "center_longitude": 77.5946,
        "radius_m": 100,
        "is_active": True,
    }
    gf = await client.post("/api/v1/geofences", json=geofence_payload, headers=headers)
    assert gf.status_code == 201, gf.text

    t0 = NOW

    inside_payload = {
        "id": 18001,
        "deviceId": 1801,
        "fixTime": iso(t0),
        "latitude": 12.9716,
        "longitude": 77.5946,
        "speed": 10.0,
        "attributes": {"ignition": True, "motion": True, "power": True},
    }
    result = await ingest_traccar_position(inside_payload, now=t0 + timedelta(seconds=1))
    assert result.status == "ingested"

    t1 = t0 + timedelta(seconds=30)
    outside_payload = {
        "id": 18002,
        "deviceId": 1801,
        "fixTime": iso(t1),
        "latitude": 13.1,
        "longitude": 77.6,
        "speed": 10.0,
        "attributes": {"ignition": True, "motion": True, "power": True},
    }
    result2 = await ingest_traccar_position(outside_payload, now=t1 + timedelta(seconds=1))
    assert result2.status == "ingested"

    import uuid as _uuid

    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO alerts (id, tenant_id, vehicle_id, alert_type, severity, status, occurred_at, message) "
            "VALUES (%s, %s, %s, 'overspeed', 'medium', 'open', %s, 'Speeding')",
            (_uuid.uuid4(), _uuid.UUID(company["id"]), _uuid.UUID(vehicle["id"]), t0),
        )

    events = await client.get("/api/v1/geofences/events", headers=headers)
    assert events.status_code == 200, events.text
    body = events.json()
    assert set(body) == {"items", "total", "page", "page_size"}
    assert body["total"] == 2
    assert all(e["alert_type"] in ("geofence_entry", "geofence_exit") for e in body["items"])
    assert [e["alert_type"] for e in body["items"]] == ["geofence_exit", "geofence_entry"]

    open_events = await client.get("/api/v1/geofences/events", params={"status": "open"}, headers=headers)
    assert open_events.status_code == 200
    assert open_events.json()["total"] == 2

    bad_status = await client.get("/api/v1/geofences/events", params={"status": "closed"}, headers=headers)
    assert bad_status.status_code == 400
    assert bad_status.json()["error"]["code"] == "invalid_status"

    by_vehicle = await client.get(
        "/api/v1/geofences/events", params={"vehicle_id": vehicle["id"]}, headers=headers
    )
    assert by_vehicle.status_code == 200
    assert by_vehicle.json()["total"] == 2

    bad_vehicle = await client.get(
        "/api/v1/geofences/events", params={"vehicle_id": str(_uuid.uuid4())}, headers=headers
    )
    assert bad_vehicle.status_code == 404
    assert bad_vehicle.json()["error"]["code"] == "not_found"

    window = await client.get(
        "/api/v1/geofences/events",
        params={"from": iso(t0), "to": iso(t1)},
        headers=headers,
    )
    assert window.status_code == 200
    assert window.json()["total"] == 2

    page_1 = await client.get(
        "/api/v1/geofences/events", params={"page_size": 1, "page": 1}, headers=headers
    )
    page_2 = await client.get(
        "/api/v1/geofences/events", params={"page_size": 1, "page": 2}, headers=headers
    )
    page_3 = await client.get(
        "/api/v1/geofences/events", params={"page_size": 1, "page": 3}, headers=headers
    )
    assert len(page_1.json()["items"]) == 1
    assert page_1.json()["total"] == 2
    assert len(page_2.json()["items"]) == 1
    assert page_3.json()["items"] == []

    for bad_page in ({"page": 0}, {"page_size": 0}, {"page_size": 101}):
        err = await client.get("/api/v1/geofences/events", params=bad_page, headers=headers)
        assert err.status_code == 422

    _, session_b = await _company(
        client, platform_admin, email="geo-events-b@co.in", name="Geo Events B"
    )
    headers_b = bearer(session_b["access_token"])
    other = await client.get("/api/v1/geofences/events", headers=headers_b)
    assert other.status_code == 200
    assert other.json()["total"] == 0

async def test_geofence_list_can_load_all_for_selectors(client, platform_admin):
    company, session = await _company(
        client, platform_admin, email="geo-selector@co.in", name="Geo Selector"
    )
    token = session["access_token"]
    headers = bearer(token)

    for index in range(30):
        response = await client.post(
            "/api/v1/geofences",
            json={
                "name": f"Selector Zone {index}",
                "shape_type": "circle",
                "center_latitude": 12.97,
                "center_longitude": 77.59,
                "radius_m": 500,
                "is_active": True,
            },
            headers=headers,
        )
        assert response.status_code == 201, response.text

    first_page = await client.get("/api/v1/geofences", headers=headers)
    assert first_page.status_code == 200
    assert first_page.json()["total"] == 30
    assert len(first_page.json()["items"]) == 25

    all_geofences = await client.get(
        "/api/v1/geofences", params={"page_size": 100}, headers=headers
    )
    assert all_geofences.status_code == 200
    assert all_geofences.json()["total"] == 30
    assert len(all_geofences.json()["items"]) == 30


async def test_geofence_delete_lists_all_blocking_rule_names(client, platform_admin):
    company, session = await _company(
        client, platform_admin, email="geo-blocked-names@co.in", name="Geo Blocked Names"
    )
    token = session["access_token"]
    headers = bearer(token)

    geofence = await client.post(
        "/api/v1/geofences",
        json={
            "name": "Shared Zone",
            "shape_type": "circle",
            "center_latitude": 12.97,
            "center_longitude": 77.59,
            "radius_m": 500,
            "is_active": True,
        },
        headers=headers,
    )
    assert geofence.status_code == 201, geofence.text
    geofence_id = geofence.json()["id"]

    await _create_rule(
        client,
        headers,
        name="Alpha rule",
        alert_type="geofence_entry",
        severity="high",
        cooldown_seconds=0,
        geofence_ids=[geofence_id],
    )
    await _create_rule(
        client,
        headers,
        name="Beta rule",
        alert_type="geofence_exit",
        severity="medium",
        cooldown_seconds=0,
        geofence_ids=[geofence_id],
    )

    blocked = await client.delete(f"/api/v1/geofences/{geofence_id}", headers=headers)
    assert blocked.status_code == 409, blocked.text
    body = blocked.json()
    assert body["error"]["code"] == "geofence_in_use"
    assert body["error"]["details"]["rule_names"] == ["Alpha rule", "Beta rule"]
    assert "Alpha rule" in body["error"]["message"]
    assert "Beta rule" in body["error"]["message"]
