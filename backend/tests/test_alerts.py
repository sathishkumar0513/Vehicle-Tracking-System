"""Alert rules and alerts tests: CRUD, workflow, permissions, tenant isolation and RLS."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from tests.db_utils import app_connection, fetch_all, fetch_one, owner_dsn
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok

NOW = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)

RULE_FIELDS = {
    "id",
    "name",
    "description",
    "alert_type",
    "severity",
    "vehicle_id",
    "vehicle_registration_number",
    "geofence_ids",
    "geofence_names",
    "inactive_geofence_ids",
    "deleted_geofence_ids",
    "threshold",
    "cooldown_seconds",
    "is_active",
    "created_by",
    "updated_by",
    "created_at",
    "updated_at",
}
ALERT_FIELDS = {
    "id",
    "vehicle_id",
    "registration_number",
    "device_id",
    "trip_id",
    "rule_id",
    "alert_type",
    "severity",
    "status",
    "occurred_at",
    "position_id",
    "message",
    "details",
    "acknowledged_by",
    "acknowledged_at",
    "resolved_by",
    "resolved_at",
    "created_at",
    "updated_at",
}
PAGE_FIELDS = {"items", "total", "page", "page_size"}


def iso(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def parse_dt(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _uuid_or_none(value: str | None) -> uuid.UUID | None:
    return uuid.UUID(value) if value is not None else None


async def _company(client, platform_admin, *, email: str, name: str = "Alert Co"):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name=name, admin_email=email
    )
    session = await login_ok(client, email)
    return company, session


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


async def _create_rule(client, headers, **payload):
    response = await client.post("/api/v1/alerts/rules", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def _create_geofence(
    client, headers, name: str, latitude: float, longitude: float
) -> dict:
    response = await client.post(
        "/api/v1/geofences",
        json={
            "name": name,
            "shape_type": "circle",
            "center_latitude": latitude,
            "center_longitude": longitude,
            "radius_m": 500,
        },
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _list_alerts(client, headers, **params):
    return await client.get("/api/v1/alerts", params=params, headers=headers)


def _insert_alert(
    tenant_id: str,
    *,
    occurred_at: datetime,
    alert_type: str = "overspeed",
    severity: str = "medium",
    status: str = "open",
    vehicle_id: str | None = None,
    device_id: str | None = None,
    trip_id: str | None = None,
    rule_id: str | None = None,
    position_id: str | None = None,
    message: str = "Alert",
    details: dict | None = None,
    acknowledged_by: str | None = None,
    acknowledged_at: datetime | None = None,
    resolved_by: str | None = None,
    resolved_at: datetime | None = None,
) -> str:
    alert_id = str(uuid.uuid4())
    if status == "acknowledged" and acknowledged_at is None:
        acknowledged_at = occurred_at + timedelta(seconds=1)
    if status == "resolved" and resolved_at is None:
        resolved_at = occurred_at + timedelta(seconds=1)
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO alerts (id, tenant_id, vehicle_id, device_id, trip_id, rule_id, "
            "alert_type, severity, status, occurred_at, position_id, message, details, "
            "acknowledged_by, acknowledged_at, resolved_by, resolved_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s)",
            (
                uuid.UUID(alert_id),
                uuid.UUID(tenant_id),
                _uuid_or_none(vehicle_id),
                _uuid_or_none(device_id),
                _uuid_or_none(trip_id),
                _uuid_or_none(rule_id),
                alert_type,
                severity,
                status,
                occurred_at,
                _uuid_or_none(position_id),
                message,
                json.dumps(details or {}),
                _uuid_or_none(acknowledged_by),
                acknowledged_at,
                _uuid_or_none(resolved_by),
                resolved_at,
            ),
        )
    return alert_id


async def test_alert_rule_create_validation_and_audit(client, platform_admin):
    company_a, session_a = await _company(
        client, platform_admin, email="alertrule@co.in", name="Alert Rule Co"
    )
    token_a = session_a["access_token"]
    admin_a = session_a["user"]
    headers_a = bearer(token_a)
    vehicle = await create_vehicle(client, token_a, registration_number="KA01AR0001")

    _, session_b = await _company(
        client, platform_admin, email="alertrule-b@co.in", name="Alert Rule B"
    )
    vehicle_b = await create_vehicle(
        client, session_b["access_token"], registration_number="KA01AR0002"
    )

    created = await client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "  Fleet Overspeed  ",
            "description": "  Highway limit ",
            "alert_type": "OVERSPEED",
            "severity": "High",
            "threshold": {"speed_kmh": 80},
            "cooldown_seconds": 300,
        },
        headers=headers_a,
    )
    assert created.status_code == 201, created.text
    rule = created.json()
    assert set(rule) == RULE_FIELDS
    assert rule["name"] == "Fleet Overspeed"
    assert rule["description"] == "Highway limit"
    assert rule["alert_type"] == "overspeed"
    assert rule["severity"] == "high"
    assert rule["vehicle_id"] is None
    assert rule["vehicle_registration_number"] is None
    assert rule["threshold"] == {"speed_kmh": 80}
    assert rule["cooldown_seconds"] == 300
    assert rule["is_active"] is True
    assert rule["created_by"] == admin_a["id"]
    assert rule["updated_by"] == admin_a["id"]
    assert rule["created_at"] is not None
    assert rule["updated_at"] is not None

    scoped = await client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "Bus offline",
            "description": "   ",
            "alert_type": "offline",
            "severity": "critical",
            "vehicle_id": vehicle["id"],
            "threshold": {"offline_minutes": 15},
            "cooldown_seconds": 600,
        },
        headers=headers_a,
    )
    assert scoped.status_code == 201, scoped.text
    scoped_body = scoped.json()
    assert scoped_body["description"] is None
    assert scoped_body["alert_type"] == "offline"
    assert scoped_body["severity"] == "critical"
    assert scoped_body["vehicle_id"] == vehicle["id"]
    assert scoped_body["vehicle_registration_number"] == "KA01AR0001"
    assert scoped_body["threshold"] == {"offline_minutes": 15}
    assert scoped_body["cooldown_seconds"] == 600

    emergency = await client.post(
        "/api/v1/alerts/rules",
        json={"name": "SOS", "alert_type": "emergency"},
        headers=headers_a,
    )
    assert emergency.status_code == 201, emergency.text
    emergency_body = emergency.json()
    assert emergency_body["severity"] == "medium"
    assert emergency_body["threshold"] == {}
    assert emergency_body["cooldown_seconds"] == 0
    assert emergency_body["is_active"] is True
    assert emergency_body["vehicle_id"] is None

    for name, alert_type, threshold in (
        ("Boundary high", "overspeed", {"speed_kmh": 300}),
        ("Boundary offline", "offline", {"offline_minutes": 1}),
        ("Boundary stoppage", "unusual_stoppage", {"stoppage_minutes": 5}),
    ):
        ok = await client.post(
            "/api/v1/alerts/rules",
            json={"name": name, "alert_type": alert_type, "threshold": threshold},
            headers=headers_a,
        )
        assert ok.status_code == 201, (name, ok.text)

    bad_thresholds = (
        ("Bad missing", "overspeed", {}),
        ("Bad zero", "overspeed", {"speed_kmh": 0}),
        ("Bad negative", "overspeed", {"speed_kmh": -5}),
        ("Bad high", "overspeed", {"speed_kmh": 301}),
        ("Bad bool", "overspeed", {"speed_kmh": True}),
        ("Bad string", "overspeed", {"speed_kmh": "80"}),
        ("Bad huge", "overspeed", {"speed_kmh": 10**400}),
        ("Bad extra", "overspeed", {"speed_kmh": 60, "window": 1}),
        ("Bad offline missing", "offline", {"speed_kmh": 10}),
        ("Bad offline zero", "offline", {"offline_minutes": 0}),
        ("Bad offline high", "offline", {"offline_minutes": 10081}),
        ("Bad stoppage", "unusual_stoppage", {}),
        ("Bad ignition key", "ignition_on", {"speed_kmh": 50}),
    )
    for name, alert_type, threshold in bad_thresholds:
        response = await client.post(
            "/api/v1/alerts/rules",
            json={"name": name, "alert_type": alert_type, "threshold": threshold},
            headers=headers_a,
        )
        assert response.status_code == 400, (name, response.text)
        assert response.json()["error"]["code"] == "invalid_threshold"

    invalid_payloads = (
        {"name": "Bad type", "alert_type": "speeding"},
        {"name": "Bad severity", "alert_type": "ignition_on", "severity": "urgent"},
        {"name": "   ", "alert_type": "ignition_on"},
        {"name": "x" * 101, "alert_type": "ignition_on"},
        {"name": "Bad cooldown", "alert_type": "ignition_on", "cooldown_seconds": -1},
        {
            "name": "Bad cooldown high",
            "alert_type": "ignition_on",
            "cooldown_seconds": 604801,
        },
        {"name": "Bad threshold shape", "alert_type": "ignition_on", "threshold": []},
        {"alert_type": "ignition_on"},
    )
    for payload in invalid_payloads:
        response = await client.post("/api/v1/alerts/rules", json=payload, headers=headers_a)
        assert response.status_code == 422, (payload, response.text)
        assert response.json()["error"]["code"] == "validation_error"

    duplicate = await client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "  fleet OVERSPEED ",
            "alert_type": "overspeed",
            "threshold": {"speed_kmh": 50},
        },
        headers=headers_a,
    )
    assert duplicate.status_code == 409, duplicate.text
    assert duplicate.json()["error"]["code"] == "name_exists"

    for bad_vehicle in (str(uuid.uuid4()), vehicle_b["id"]):
        missing = await client.post(
            "/api/v1/alerts/rules",
            json={
                "name": f"Bad vehicle {bad_vehicle[:8]}",
                "alert_type": "ignition_on",
                "vehicle_id": bad_vehicle,
            },
            headers=headers_a,
        )
        assert missing.status_code == 404, missing.text
        assert missing.json()["error"]["code"] == "not_found"

    archived_vehicle = await create_vehicle(
        client, token_a, registration_number="KA01AR0003"
    )
    archived = await client.delete(
        f"/api/v1/vehicles/{archived_vehicle['id']}", headers=headers_a
    )
    assert archived.status_code == 204, archived.text
    on_archived = await client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "Rule on archived",
            "alert_type": "ignition_on",
            "vehicle_id": archived_vehicle["id"],
        },
        headers=headers_a,
    )
    assert on_archived.status_code == 404

    created_rules = fetch_all(
        "SELECT name, threshold, created_by FROM alert_rules WHERE tenant_id = %s",
        (uuid.UUID(company_a["id"]),),
    )
    assert len(created_rules) == 6
    stored = {row[0]: row for row in created_rules}
    assert stored["Fleet Overspeed"][1] == {"speed_kmh": 80}
    assert stored["Fleet Overspeed"][2] == uuid.UUID(admin_a["id"])

    audit_actions = fetch_all(
        "SELECT action, resource_type FROM audit_logs WHERE resource_type = 'alert_rule'"
    )
    assert len(audit_actions) == 6
    assert {row[0] for row in audit_actions} == {"alert_rule.create"}
    assert {row[1] for row in audit_actions} == {"alert_rule"}


async def test_alert_rule_list_get_patch_and_soft_delete(client, platform_admin):
    company_a, session_a = await _company(
        client, platform_admin, email="alertlist@co.in", name="Alert List Co"
    )
    token_a = session_a["access_token"]
    admin_a = session_a["user"]
    headers_a = bearer(token_a)
    vehicle_1 = await create_vehicle(client, token_a, registration_number="KA01AL1001")
    vehicle_2 = await create_vehicle(client, token_a, registration_number="KA01AL1002")
    company_b, session_b = await _company(
        client, platform_admin, email="alertlist-b@co.in", name="Alert List B"
    )
    token_b = session_b["access_token"]
    headers_b = bearer(token_b)
    vehicle_b = await create_vehicle(client, token_b, registration_number="KA01AL1003")

    r1 = await _create_rule(
        client,
        headers_a,
        name="A overspeed",
        description="Initial",
        alert_type="overspeed",
        threshold={"speed_kmh": 60},
    )
    await asyncio.sleep(0.01)
    r2 = await _create_rule(
        client,
        headers_a,
        name="B offline",
        alert_type="offline",
        severity="high",
        vehicle_id=vehicle_1["id"],
        threshold={"offline_minutes": 10},
        is_active=False,
    )
    await asyncio.sleep(0.01)
    r3 = await _create_rule(
        client,
        headers_a,
        name="C ignition",
        alert_type="ignition_on",
        vehicle_id=vehicle_2["id"],
    )
    rb = await _create_rule(
        client, headers_b, name="B rule", alert_type="ignition_on"
    )

    listed = await client.get("/api/v1/alerts/rules", headers=headers_a)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert set(body) == PAGE_FIELDS
    assert body["total"] == 3
    assert body["page"] == 1
    assert body["page_size"] == 25
    assert [row["id"] for row in body["items"]] == [r3["id"], r2["id"], r1["id"]]
    assert all(set(row) == RULE_FIELDS for row in body["items"])
    assert body["items"][0]["vehicle_registration_number"] == "KA01AL1002"
    assert body["items"][1]["vehicle_registration_number"] == "KA01AL1001"
    assert body["items"][2]["vehicle_registration_number"] is None
    assert body["items"][0]["threshold"] == {}
    assert body["items"][1]["threshold"] == {"offline_minutes": 10}

    by_type = await client.get(
        "/api/v1/alerts/rules", params={"type": "offline"}, headers=headers_a
    )
    assert [row["id"] for row in by_type.json()["items"]] == [r2["id"]]
    by_type_upper = await client.get(
        "/api/v1/alerts/rules", params={"type": "OVERSPEED"}, headers=headers_a
    )
    assert [row["id"] for row in by_type_upper.json()["items"]] == [r1["id"]]
    bad_type = await client.get(
        "/api/v1/alerts/rules", params={"type": "lost"}, headers=headers_a
    )
    assert bad_type.status_code == 400
    assert bad_type.json()["error"]["code"] == "invalid_alert_type"

    active = await client.get(
        "/api/v1/alerts/rules", params={"is_active": "true"}, headers=headers_a
    )
    assert [row["id"] for row in active.json()["items"]] == [r3["id"], r1["id"]]
    inactive = await client.get(
        "/api/v1/alerts/rules", params={"is_active": "false"}, headers=headers_a
    )
    assert [row["id"] for row in inactive.json()["items"]] == [r2["id"]]
    bad_active = await client.get(
        "/api/v1/alerts/rules", params={"is_active": "banana"}, headers=headers_a
    )
    assert bad_active.status_code == 422

    by_vehicle = await client.get(
        "/api/v1/alerts/rules", params={"vehicle_id": vehicle_1["id"]}, headers=headers_a
    )
    assert [row["id"] for row in by_vehicle.json()["items"]] == [r2["id"]]
    by_vehicle_2 = await client.get(
        "/api/v1/alerts/rules", params={"vehicle_id": vehicle_2["id"]}, headers=headers_a
    )
    assert [row["id"] for row in by_vehicle_2.json()["items"]] == [r3["id"]]
    for bad_vehicle in (str(uuid.uuid4()), vehicle_b["id"]):
        missing_vehicle = await client.get(
            "/api/v1/alerts/rules",
            params={"vehicle_id": bad_vehicle},
            headers=headers_a,
        )
        assert missing_vehicle.status_code == 404

    page_1 = await client.get(
        "/api/v1/alerts/rules", params={"page_size": 2, "page": 1}, headers=headers_a
    )
    page_2 = await client.get(
        "/api/v1/alerts/rules", params={"page_size": 2, "page": 2}, headers=headers_a
    )
    page_3 = await client.get(
        "/api/v1/alerts/rules", params={"page_size": 2, "page": 3}, headers=headers_a
    )
    assert [row["id"] for row in page_1.json()["items"]] == [r3["id"], r2["id"]]
    assert [row["id"] for row in page_2.json()["items"]] == [r1["id"]]
    assert page_3.json()["items"] == []
    assert page_3.json()["total"] == 3
    for bad_page in ({"page": 0}, {"page_size": 0}, {"page_size": 101}):
        error = await client.get("/api/v1/alerts/rules", params=bad_page, headers=headers_a)
        assert error.status_code == 422

    detail = await client.get(f"/api/v1/alerts/rules/{r1['id']}", headers=headers_a)
    assert detail.status_code == 200, detail.text
    detail_body = detail.json()
    assert set(detail_body) == RULE_FIELDS
    assert detail_body["name"] == "A overspeed"
    assert detail_body["description"] == "Initial"
    assert detail_body["created_at"] == r1["created_at"]
    assert (
        await client.get(f"/api/v1/alerts/rules/{uuid.uuid4()}", headers=headers_a)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/alerts/rules/{rb['id']}", headers=headers_a)
    ).status_code == 404
    assert (
        await client.get("/api/v1/alerts/rules/not-a-uuid", headers=headers_a)
    ).status_code == 422
    other_list = await client.get("/api/v1/alerts/rules", headers=headers_b)
    assert [row["id"] for row in other_list.json()["items"]] == [rb["id"]]

    # Archived vehicles keep their rules; filtering and detail still work.
    archived = await client.delete(
        f"/api/v1/vehicles/{vehicle_2['id']}", headers=headers_a
    )
    assert archived.status_code == 204, archived.text
    archived_rules = await client.get(
        "/api/v1/alerts/rules", params={"vehicle_id": vehicle_2["id"]}, headers=headers_a
    )
    assert archived_rules.status_code == 200
    assert [row["id"] for row in archived_rules.json()["items"]] == [r3["id"]]
    assert archived_rules.json()["items"][0]["vehicle_registration_number"] == "KA01AL1002"
    archived_detail = await client.get(f"/api/v1/alerts/rules/{r3['id']}", headers=headers_a)
    assert archived_detail.status_code == 200
    assert archived_detail.json()["vehicle_registration_number"] == "KA01AL1002"

    # Patch: change many fields at once; the scoped vehicle renders its registration.
    patched = await client.patch(
        f"/api/v1/alerts/rules/{r1['id']}",
        json={
            "name": "A overspeed v2",
            "description": None,
            "severity": "critical",
            "threshold": {"speed_kmh": 90},
            "cooldown_seconds": 120,
            "is_active": False,
            "vehicle_id": vehicle_1["id"],
        },
        headers=headers_a,
    )
    assert patched.status_code == 200, patched.text
    updated = patched.json()
    assert set(updated) == RULE_FIELDS
    assert updated["name"] == "A overspeed v2"
    assert updated["description"] is None
    assert updated["severity"] == "critical"
    assert updated["threshold"] == {"speed_kmh": 90}
    assert updated["cooldown_seconds"] == 120
    assert updated["is_active"] is False
    assert updated["vehicle_id"] == vehicle_1["id"]
    assert updated["vehicle_registration_number"] == "KA01AL1001"
    assert updated["created_by"] == admin_a["id"]
    assert updated["updated_by"] == admin_a["id"]
    assert updated["created_at"] == r1["created_at"]

    # Null scope clears the vehicle restriction.
    cleared = await client.patch(
        f"/api/v1/alerts/rules/{r1['id']}",
        json={"vehicle_id": None},
        headers=headers_a,
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["vehicle_id"] is None
    assert cleared.json()["vehicle_registration_number"] is None

    # Existing scoped rule on an archived vehicle can still be edited elsewhere.
    unchanged_scope = await client.patch(
        f"/api/v1/alerts/rules/{r3['id']}",
        json={"cooldown_seconds": 45},
        headers=headers_a,
    )
    assert unchanged_scope.status_code == 200, unchanged_scope.text
    assert unchanged_scope.json()["vehicle_id"] == vehicle_2["id"]
    assert unchanged_scope.json()["cooldown_seconds"] == 45

    # Switching type validates the merged threshold.
    bad_type_patch = await client.patch(
        f"/api/v1/alerts/rules/{r3['id']}",
        json={"alert_type": "overspeed"},
        headers=headers_a,
    )
    assert bad_type_patch.status_code == 400
    assert bad_type_patch.json()["error"]["code"] == "invalid_threshold"
    assert (
        await client.get(f"/api/v1/alerts/rules/{r3['id']}", headers=headers_a)
    ).json()["alert_type"] == "ignition_on"
    good_type_patch = await client.patch(
        f"/api/v1/alerts/rules/{r3['id']}",
        json={"alert_type": "overspeed", "threshold": {"speed_kmh": 70}},
        headers=headers_a,
    )
    assert good_type_patch.status_code == 200, good_type_patch.text
    assert good_type_patch.json()["alert_type"] == "overspeed"
    assert good_type_patch.json()["threshold"] == {"speed_kmh": 70}
    bad_threshold_patch = await client.patch(
        f"/api/v1/alerts/rules/{r3['id']}",
        json={"threshold": {"speed_kmh": 0}},
        headers=headers_a,
    )
    assert bad_threshold_patch.status_code == 400
    assert bad_threshold_patch.json()["error"]["code"] == "invalid_threshold"
    assert (
        await client.get(f"/api/v1/alerts/rules/{r3['id']}", headers=headers_a)
    ).json()["threshold"] == {"speed_kmh": 70}

    # Duplicate name on patch is case-insensitive; empty patch is a no-op.
    duplicate = await client.patch(
        f"/api/v1/alerts/rules/{r2['id']}",
        json={"name": "a OVERSPEED v2"},
        headers=headers_a,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "name_exists"
    noop = await client.patch(
        f"/api/v1/alerts/rules/{r2['id']}", json={}, headers=headers_a
    )
    assert noop.status_code == 200, noop.text
    assert noop.json()["name"] == "B offline"
    assert noop.json()["threshold"] == {"offline_minutes": 10}

    for bad_patch, expected_status in (
        ({"severity": "urgent"}, 422),
        ({"cooldown_seconds": -5}, 422),
        ({"threshold": {"offline_minutes": 0}}, 400),
        ({"vehicle_id": str(uuid.uuid4())}, 404),
        ({"vehicle_id": vehicle_2["id"]}, 404),
        ({"vehicle_id": vehicle_b["id"]}, 404),
    ):
        error = await client.patch(
            f"/api/v1/alerts/rules/{r2['id']}", json=bad_patch, headers=headers_a
        )
        assert error.status_code == expected_status, (bad_patch, error.text)
    assert (
        await client.patch(
            f"/api/v1/alerts/rules/{uuid.uuid4()}", json={}, headers=headers_a
        )
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/alerts/rules/{rb['id']}", json={"name": "Hacked"}, headers=headers_a
        )
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/alerts/rules/{rb['id']}", headers=headers_b)
    ).json()["name"] == "B rule"

    # Soft delete hides the rule, keeps its history and frees the name.
    deleted = await client.delete(f"/api/v1/alerts/rules/{r1['id']}", headers=headers_a)
    assert deleted.status_code == 204, deleted.text
    stored = fetch_one(
        "SELECT deleted_at IS NOT NULL, is_active FROM alert_rules WHERE id = %s",
        (uuid.UUID(r1["id"]),),
    )
    assert stored == (True, False)
    assert (
        await client.get(f"/api/v1/alerts/rules/{r1['id']}", headers=headers_a)
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/alerts/rules/{r1['id']}", json={"name": "Nope"}, headers=headers_a
        )
    ).status_code == 404
    assert (
        await client.delete(f"/api/v1/alerts/rules/{r1['id']}", headers=headers_a)
    ).status_code == 404
    after_delete = await client.get("/api/v1/alerts/rules", headers=headers_a)
    assert [row["id"] for row in after_delete.json()["items"]] == [r3["id"], r2["id"]]
    assert after_delete.json()["total"] == 2

    recreated = await _create_rule(
        client,
        headers_a,
        name="a overspeed v2",
        alert_type="overspeed",
        threshold={"speed_kmh": 50},
    )
    assert recreated["id"] != r1["id"]
    audit_rows = fetch_all(
        "SELECT action, actor_user_id, before, after FROM audit_logs "
        "WHERE resource_type = 'alert_rule' AND resource_id = %s ORDER BY created_at",
        (r1["id"],),
    )
    actions = [row[0] for row in audit_rows]
    assert actions[0] == "alert_rule.create"
    assert "alert_rule.update" in actions
    assert actions[-1] == "alert_rule.delete"
    delete_row = audit_rows[-1]
    assert delete_row[1] == uuid.UUID(admin_a["id"])
    assert delete_row[2]["name"] == "A overspeed v2"
    assert delete_row[3] is None


async def test_alert_list_detail_acknowledge_resolve_and_roles(client, platform_admin):
    company_a, session_a = await _company(
        client, platform_admin, email="alerts@co.in", name="Alerts Co"
    )
    token_a = session_a["access_token"]
    admin_a = session_a["user"]
    headers_a = bearer(token_a)
    company_b, session_b = await _company(
        client, platform_admin, email="alerts-b@co.in", name="Alerts B"
    )
    token_b = session_b["access_token"]
    admin_b = session_b["user"]
    headers_b = bearer(token_b)

    vehicle_a1 = await create_vehicle(client, token_a, registration_number="KA01AL0001")
    vehicle_a2 = await create_vehicle(client, token_a, registration_number="KA01AL0002")
    vehicle_b1 = await create_vehicle(client, token_b, registration_number="KA01LB0001")

    rule_a = await _create_rule(
        client,
        headers_a,
        name="Overspeed 80",
        alert_type="overspeed",
        severity="high",
        threshold={"speed_kmh": 80},
        cooldown_seconds=60,
    )
    rule_b = await _create_rule(
        client,
        headers_b,
        name="Overspeed 80",
        alert_type="overspeed",
        threshold={"speed_kmh": 80},
    )

    t = NOW
    position_id = str(uuid.uuid4())
    alert1 = _insert_alert(
        company_a["id"],
        occurred_at=t + timedelta(seconds=100),
        alert_type="overspeed",
        severity="medium",
        status="open",
        vehicle_id=vehicle_a1["id"],
        rule_id=rule_a["id"],
        position_id=position_id,
        message="Over speed",
        details={"speed_kmh": 85},
    )
    alert2 = _insert_alert(
        company_a["id"],
        occurred_at=t + timedelta(seconds=200),
        alert_type="offline",
        severity="high",
        status="acknowledged",
        vehicle_id=vehicle_a1["id"],
        message="Device offline",
        acknowledged_by=admin_a["id"],
        acknowledged_at=t + timedelta(seconds=210),
    )
    alert3 = _insert_alert(
        company_a["id"],
        occurred_at=t + timedelta(seconds=300),
        alert_type="ignition_on",
        severity="low",
        status="resolved",
        vehicle_id=vehicle_a2["id"],
        message="Ignition on",
        resolved_by=admin_a["id"],
        resolved_at=t + timedelta(seconds=310),
    )
    alert4 = _insert_alert(
        company_a["id"],
        occurred_at=t + timedelta(seconds=50),
        alert_type="overspeed",
        severity="high",
        status="open",
        vehicle_id=vehicle_a2["id"],
        rule_id=rule_a["id"],
        message="High speed",
        details={"speed_kmh": 120},
    )
    alert5 = _insert_alert(
        company_a["id"],
        occurred_at=t + timedelta(seconds=400),
        alert_type="power_disconnect",
        severity="medium",
        status="open",
        message="Power cut",
    )
    alert6 = _insert_alert(
        company_b["id"],
        occurred_at=t + timedelta(seconds=150),
        alert_type="overspeed",
        severity="medium",
        status="open",
        vehicle_id=vehicle_b1["id"],
        rule_id=rule_b["id"],
        message="B speed",
    )

    listed = await _list_alerts(client, headers_a)
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert set(body) == PAGE_FIELDS
    assert body["total"] == 5
    assert body["page"] == 1
    assert body["page_size"] == 25
    assert [row["id"] for row in body["items"]] == [
        alert5,
        alert3,
        alert2,
        alert1,
        alert4,
    ]
    assert all(set(row) == ALERT_FIELDS for row in body["items"])
    item1 = next(row for row in body["items"] if row["id"] == alert1)
    assert item1["vehicle_id"] == vehicle_a1["id"]
    assert item1["registration_number"] == "KA01AL0001"
    assert item1["device_id"] is None
    assert item1["trip_id"] is None
    assert item1["rule_id"] == rule_a["id"]
    assert item1["alert_type"] == "overspeed"
    assert item1["severity"] == "medium"
    assert item1["status"] == "open"
    assert parse_dt(item1["occurred_at"]) == t + timedelta(seconds=100)
    assert item1["position_id"] == position_id
    assert item1["message"] == "Over speed"
    assert item1["details"] == {"speed_kmh": 85}
    assert item1["acknowledged_by"] is None
    assert item1["acknowledged_at"] is None
    assert item1["resolved_by"] is None
    assert item1["resolved_at"] is None
    assert item1["created_at"] is not None
    assert item1["updated_at"] is not None

    item2 = next(row for row in body["items"] if row["id"] == alert2)
    assert item2["status"] == "acknowledged"
    assert item2["acknowledged_by"] == admin_a["id"]
    assert parse_dt(item2["acknowledged_at"]) == t + timedelta(seconds=210)
    assert item2["resolved_by"] is None
    item3 = next(row for row in body["items"] if row["id"] == alert3)
    assert item3["status"] == "resolved"
    assert item3["resolved_by"] == admin_a["id"]
    assert parse_dt(item3["resolved_at"]) == t + timedelta(seconds=310)
    assert item3["acknowledged_by"] is None
    item5 = next(row for row in body["items"] if row["id"] == alert5)
    assert item5["vehicle_id"] is None
    assert item5["registration_number"] is None

    # Status filters (case-insensitive) and validation.
    open_alerts = await _list_alerts(client, headers_a, status="open")
    assert [row["id"] for row in open_alerts.json()["items"]] == [alert5, alert1, alert4]
    assert open_alerts.json()["total"] == 3
    acked = await _list_alerts(client, headers_a, status="acknowledged")
    assert [row["id"] for row in acked.json()["items"]] == [alert2]
    resolved = await _list_alerts(client, headers_a, status="resolved")
    assert [row["id"] for row in resolved.json()["items"]] == [alert3]
    assert (
        await _list_alerts(client, headers_a, status="OPEN")
    ).json() == open_alerts.json()
    bad_status = await _list_alerts(client, headers_a, status="closed")
    assert bad_status.status_code == 400
    assert bad_status.json()["error"]["code"] == "invalid_status"

    # Type filters and validation.
    overspeed = await _list_alerts(client, headers_a, type="overspeed")
    assert [row["id"] for row in overspeed.json()["items"]] == [alert1, alert4]
    assert overspeed.json()["total"] == 2
    offline = await _list_alerts(client, headers_a, type="offline")
    assert [row["id"] for row in offline.json()["items"]] == [alert2]
    power = await _list_alerts(client, headers_a, type="power_disconnect")
    assert [row["id"] for row in power.json()["items"]] == [alert5]
    upper = await _list_alerts(client, headers_a, type="OVERSPEED")
    assert upper.json() == overspeed.json()
    bad_type = await _list_alerts(client, headers_a, type="lost")
    assert bad_type.status_code == 400
    assert bad_type.json()["error"]["code"] == "invalid_alert_type"
    combined = await _list_alerts(
        client, headers_a, status="open", type="overspeed"
    )
    assert [row["id"] for row in combined.json()["items"]] == [alert1, alert4]

    # Vehicle filter and tenant scoping.
    by_v1 = await _list_alerts(client, headers_a, vehicle_id=vehicle_a1["id"])
    assert [row["id"] for row in by_v1.json()["items"]] == [alert2, alert1]
    by_v2 = await _list_alerts(client, headers_a, vehicle_id=vehicle_a2["id"])
    assert [row["id"] for row in by_v2.json()["items"]] == [alert3, alert4]
    for bad_vehicle in (str(uuid.uuid4()), vehicle_b1["id"]):
        missing_vehicle = await _list_alerts(
            client, headers_a, vehicle_id=bad_vehicle
        )
        assert missing_vehicle.status_code == 404
        assert missing_vehicle.json()["error"]["code"] == "not_found"
    other = await _list_alerts(client, headers_b)
    assert other.status_code == 200
    assert [row["id"] for row in other.json()["items"]] == [alert6]
    assert other.json()["total"] == 1

    # Time range filters on occurred_at, both bounds inclusive.
    window = await _list_alerts(
        client, headers_a, **{"from": iso(t + timedelta(seconds=200)), "to": iso(t + timedelta(seconds=300))}
    )
    assert window.status_code == 200
    assert [row["id"] for row in window.json()["items"]] == [alert3, alert2]
    from_only = await _list_alerts(
        client, headers_a, **{"from": iso(t + timedelta(seconds=200))}
    )
    assert [row["id"] for row in from_only.json()["items"]] == [alert5, alert3, alert2]
    to_only = await _list_alerts(
        client, headers_a, to=iso(t + timedelta(seconds=100))
    )
    assert [row["id"] for row in to_only.json()["items"]] == [alert1, alert4]
    before_all = await _list_alerts(
        client, headers_a, to=iso(t - timedelta(seconds=1))
    )
    assert before_all.json()["items"] == []
    assert before_all.json()["total"] == 0
    for bad_range in (
        {"from": iso(t), "to": iso(t)},
        {"from": iso(t + timedelta(seconds=10)), "to": iso(t)},
    ):
        error = await _list_alerts(client, headers_a, **bad_range)
        assert error.status_code == 400
        assert error.json()["error"]["code"] == "invalid_time_range"

    # Pagination.
    page_1 = await _list_alerts(client, headers_a, page_size=2, page=1)
    page_2 = await _list_alerts(client, headers_a, page_size=2, page=2)
    page_3 = await _list_alerts(client, headers_a, page_size=2, page=3)
    page_4 = await _list_alerts(client, headers_a, page_size=2, page=4)
    assert [row["id"] for row in page_1.json()["items"]] == [alert5, alert3]
    assert page_1.json()["page_size"] == 2
    assert page_1.json()["total"] == 5
    assert [row["id"] for row in page_2.json()["items"]] == [alert2, alert1]
    assert [row["id"] for row in page_3.json()["items"]] == [alert4]
    assert page_4.json()["items"] == []
    assert page_4.json()["total"] == 5
    for bad_page in ({"page": 0}, {"page_size": 0}, {"page_size": 101}):
        error = await _list_alerts(client, headers_a, **bad_page)
        assert error.status_code == 422

    # Detail and cross-tenant isolation.
    detail = await client.get(f"/api/v1/alerts/{alert2}", headers=headers_a)
    assert detail.status_code == 200, detail.text
    assert set(detail.json()) == ALERT_FIELDS
    assert detail.json() == item2
    cross_detail = await client.get(f"/api/v1/alerts/{alert6}", headers=headers_a)
    assert cross_detail.status_code == 404
    assert cross_detail.json()["error"]["code"] == "not_found"
    assert (
        await client.get(f"/api/v1/alerts/{alert1}", headers=headers_b)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/alerts/{uuid.uuid4()}", headers=headers_a)
    ).status_code == 404
    assert (
        await client.get("/api/v1/alerts/not-a-uuid", headers=headers_a)
    ).status_code == 422
    assert (
        await client.post(f"/api/v1/alerts/{alert6}/acknowledge", headers=headers_a)
    ).status_code == 404
    assert (
        await client.post(f"/api/v1/alerts/{alert6}/resolve", headers=headers_a)
    ).status_code == 404
    assert fetch_one(
        "SELECT status FROM alerts WHERE id = %s", (uuid.UUID(alert6),)
    ) == ("open",)

    # Archived vehicles keep alert history.
    archived = await client.delete(
        f"/api/v1/vehicles/{vehicle_a2['id']}", headers=headers_a
    )
    assert archived.status_code == 204, archived.text
    archived_alerts = await _list_alerts(
        client, headers_a, vehicle_id=vehicle_a2["id"]
    )
    assert [row["id"] for row in archived_alerts.json()["items"]] == [alert3, alert4]
    assert archived_alerts.json()["items"][0]["registration_number"] == "KA01AL0002"
    assert (await _list_alerts(client, headers_a)).json()["total"] == 5

    # Roles: all company roles read alerts and rules; only alerts.manage roles write.
    fleet_mgr = await _invite_and_login(
        client, token_a, email="fleet@alerts.in", role="fleet_manager"
    )
    dispatcher = await _invite_and_login(
        client, token_a, email="dispatcher@alerts.in", role="dispatcher"
    )
    viewer = await _invite_and_login(
        client, token_a, email="viewer@alerts.in", role="viewer"
    )
    fleet_headers = bearer(fleet_mgr["access_token"])
    dispatcher_headers = bearer(dispatcher["access_token"])
    viewer_headers = bearer(viewer["access_token"])

    for role_session in (fleet_mgr, dispatcher, viewer):
        role_headers = bearer(role_session["access_token"])
        role_list = await _list_alerts(client, role_headers)
        assert role_list.status_code == 200, role_session["user"]["email"]
        assert role_list.json()["total"] == 5
        role_rules = await client.get("/api/v1/alerts/rules", headers=role_headers)
        assert role_rules.status_code == 200
        assert role_rules.json()["total"] == 1
        role_detail = await client.get(f"/api/v1/alerts/{alert1}", headers=role_headers)
        assert role_detail.status_code == 200

    for read_only in (dispatcher_headers, viewer_headers):
        assert (
            await client.post(f"/api/v1/alerts/{alert4}/acknowledge", headers=read_only)
        ).status_code == 403
        assert (
            await client.post(f"/api/v1/alerts/{alert4}/resolve", headers=read_only)
        ).status_code == 403
        assert (
            await client.post(
                "/api/v1/alerts/rules",
                json={"name": "Nope", "alert_type": "ignition_on"},
                headers=read_only,
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/alerts/rules/{rule_a['id']}",
                json={"cooldown_seconds": 5},
                headers=read_only,
            )
        ).status_code == 403
        assert (
            await client.delete(
                f"/api/v1/alerts/rules/{rule_a['id']}", headers=read_only
            )
        ).status_code == 403

    platform_headers = bearer(platform_admin["access_token"])
    for path in ("/api/v1/alerts", "/api/v1/alerts/rules", f"/api/v1/alerts/{alert1}"):
        forbidden = await client.get(path, headers=platform_headers)
        assert forbidden.status_code == 403, path
        assert forbidden.json()["error"]["code"] == "forbidden"
    assert (
        await client.post(f"/api/v1/alerts/{alert4}/acknowledge", headers=platform_headers)
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/alerts/rules",
            json={"name": "Platform", "alert_type": "ignition_on"},
            headers=platform_headers,
        )
    ).status_code == 403
    assert (await client.get("/api/v1/alerts")).status_code == 401
    assert (await client.get("/api/v1/alerts/rules")).status_code == 401

    # Fleet manager can manage rules.
    manager_rule = await _create_rule(
        client,
        fleet_headers,
        name="Manager idle",
        alert_type="ignition_on",
    )
    assert manager_rule["created_by"] == fleet_mgr["user"]["id"]
    manager_patch = await client.patch(
        f"/api/v1/alerts/rules/{manager_rule['id']}",
        json={"name": "Manager idle v2"},
        headers=fleet_headers,
    )
    assert manager_patch.status_code == 200, manager_patch.text
    assert manager_patch.json()["updated_by"] == fleet_mgr["user"]["id"]
    assert (
        await client.delete(
            f"/api/v1/alerts/rules/{manager_rule['id']}", headers=fleet_headers
        )
    ).status_code == 204

    # Acknowledge: open -> acknowledged, audited; other states conflict.
    acked = await client.post(f"/api/v1/alerts/{alert1}/acknowledge", headers=fleet_headers)
    assert acked.status_code == 200, acked.text
    acked_body = acked.json()
    assert set(acked_body) == ALERT_FIELDS
    assert acked_body["status"] == "acknowledged"
    assert acked_body["acknowledged_by"] == fleet_mgr["user"]["id"]
    assert acked_body["acknowledged_at"] is not None
    assert acked_body["resolved_by"] is None
    assert acked_body["resolved_at"] is None
    assert acked_body["details"] == {"speed_kmh": 85}
    stored = fetch_one(
        "SELECT status, acknowledged_by, acknowledged_at, resolved_by FROM alerts "
        "WHERE id = %s",
        (uuid.UUID(alert1),),
    )
    assert stored[0] == "acknowledged"
    assert stored[1] == uuid.UUID(fleet_mgr["user"]["id"])
    assert stored[2] is not None
    assert stored[3] is None
    audit_ack = fetch_one(
        "SELECT actor_user_id, action, resource_type, before, after FROM audit_logs "
        "WHERE action = 'alert.acknowledge' AND resource_id = %s",
        (alert1,),
    )
    assert audit_ack == (
        uuid.UUID(fleet_mgr["user"]["id"]),
        "alert.acknowledge",
        "alert",
        {"status": "open"},
        {"status": "acknowledged"},
    )
    for already in (alert1, alert2, alert3):
        conflict = await client.post(
            f"/api/v1/alerts/{already}/acknowledge", headers=headers_a
        )
        assert conflict.status_code == 409, already
        assert conflict.json()["error"]["code"] == "invalid_alert_state"
    assert (
        await client.post(f"/api/v1/alerts/{uuid.uuid4()}/acknowledge", headers=headers_a)
    ).status_code == 404

    # Resolve: acknowledged -> resolved keeps the acknowledgement fields.
    resolved_acked = await client.post(
        f"/api/v1/alerts/{alert1}/resolve", headers=headers_a
    )
    assert resolved_acked.status_code == 200, resolved_acked.text
    resolved_body = resolved_acked.json()
    assert resolved_body["status"] == "resolved"
    assert resolved_body["resolved_by"] == admin_a["id"]
    assert resolved_body["resolved_at"] is not None
    assert resolved_body["acknowledged_by"] == fleet_mgr["user"]["id"]
    assert resolved_body["acknowledged_at"] == acked_body["acknowledged_at"]
    audit_resolve = fetch_one(
        "SELECT actor_user_id, action, resource_type, before, after FROM audit_logs "
        "WHERE action = 'alert.resolve' AND resource_id = %s",
        (alert1,),
    )
    assert audit_resolve == (
        uuid.UUID(admin_a["id"]),
        "alert.resolve",
        "alert",
        {"status": "acknowledged"},
        {"status": "resolved"},
    )

    # Resolve: open -> resolved directly (no acknowledgement fields set).
    direct = await client.post(f"/api/v1/alerts/{alert4}/resolve", headers=fleet_headers)
    assert direct.status_code == 200, direct.text
    direct_body = direct.json()
    assert direct_body["status"] == "resolved"
    assert direct_body["resolved_by"] == fleet_mgr["user"]["id"]
    assert direct_body["resolved_at"] is not None
    assert direct_body["acknowledged_by"] is None
    assert direct_body["acknowledged_at"] is None
    for already_resolved in (alert1, alert3, alert4):
        conflict = await client.post(
            f"/api/v1/alerts/{already_resolved}/resolve", headers=headers_a
        )
        assert conflict.status_code == 409, already_resolved
        assert conflict.json()["error"]["code"] == "invalid_alert_state"
    assert (
        await client.post(f"/api/v1/alerts/{uuid.uuid4()}/resolve", headers=headers_a)
    ).status_code == 404
    for read_only in (dispatcher_headers, viewer_headers):
        assert (
            await client.post(f"/api/v1/alerts/{alert5}/resolve", headers=read_only)
        ).status_code == 403
    assert (
        await client.post(f"/api/v1/alerts/{alert5}/resolve", headers=platform_headers)
    ).status_code == 403
    detail_after = await client.get(f"/api/v1/alerts/{alert1}", headers=headers_a)
    assert detail_after.json() == resolved_body
    assert fetch_one(
        "SELECT status FROM alerts WHERE id = %s", (uuid.UUID(alert5),)
    ) == ("open",)
    assert fetch_one(
        "SELECT status FROM alerts WHERE id = %s", (uuid.UUID(alert6),)
    ) == ("open",)
    assert admin_b["id"] != admin_a["id"]


async def test_alert_tables_use_strict_tenant_rls(client, platform_admin):
    company_a, session_a = await _company(
        client, platform_admin, email="alert-rls-a@co.in", name="Alert RLS A"
    )
    company_b, session_b = await _company(
        client, platform_admin, email="alert-rls-b@co.in", name="Alert RLS B"
    )
    a_id = uuid.UUID(company_a["id"])
    b_id = uuid.UUID(company_b["id"])
    user_a_id = uuid.UUID(session_a["user"]["id"])
    token_a = session_a["access_token"]
    token_b = session_b["access_token"]
    headers_a = bearer(token_a)
    headers_b = bearer(token_b)

    vehicle_a = await create_vehicle(client, token_a, registration_number="KA01RA2001")
    vehicle_b = await create_vehicle(client, token_b, registration_number="KA01RB2001")
    rule_a = await _create_rule(
        client,
        headers_a,
        name="Shared rule name",
        alert_type="overspeed",
        threshold={"speed_kmh": 80},
    )
    # The same rule name is allowed in another company.
    rule_b = await _create_rule(
        client,
        headers_b,
        name="Shared rule name",
        alert_type="overspeed",
        threshold={"speed_kmh": 80},
    )

    geofence_a = await _create_geofence(client, headers_a, "RLS Zone A", 12.97, 77.59)
    geofence_b = await _create_geofence(client, headers_b, "RLS Zone B", 12.98, 77.60)
    scoped_rule_a = await _create_rule(
        client,
        headers_a,
        name="Scoped rule",
        alert_type="geofence_entry",
        geofence_ids=[geofence_a["id"]],
    )
    scoped_rule_b = await _create_rule(
        client,
        headers_b,
        name="Scoped rule",
        alert_type="geofence_entry",
        geofence_ids=[geofence_b["id"]],
    )

    alert_a = _insert_alert(
        company_a["id"],
        occurred_at=NOW,
        vehicle_id=vehicle_a["id"],
        rule_id=rule_a["id"],
        message="A alert",
    )
    alert_b = _insert_alert(
        company_b["id"],
        occurred_at=NOW,
        vehicle_id=vehicle_b["id"],
        rule_id=rule_b["id"],
        message="B alert",
    )

    # No context: nothing visible in any alert or scope table.
    with app_connection() as conn:
        for table in ("alert_rules", "alerts", "alert_rule_geofences"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table

    # Tenant A sees only its own rows; cross-tenant updates affect zero rows.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        rule_ids = [row[0] for row in conn.execute("SELECT id FROM alert_rules").fetchall()]
        assert set(rule_ids) == {
            uuid.UUID(rule_a["id"]),
            uuid.UUID(scoped_rule_a["id"]),
        }
        alert_ids = [row[0] for row in conn.execute("SELECT id FROM alerts").fetchall()]
        assert alert_ids == [uuid.UUID(alert_a)]
        scope_rule_ids = [
            row[0] for row in conn.execute("SELECT rule_id FROM alert_rule_geofences").fetchall()
        ]
        assert scope_rule_ids == [uuid.UUID(scoped_rule_a["id"])]

        updated_alert = conn.execute(
            "UPDATE alerts SET status = 'resolved', resolved_at = now() WHERE id = %s",
            (uuid.UUID(alert_b),),
        )
        assert updated_alert.rowcount == 0
        updated_rule = conn.execute(
            "UPDATE alert_rules SET name = 'Hacked' WHERE id = %s",
            (uuid.UUID(rule_b["id"]),),
        )
        assert updated_rule.rowcount == 0
        deleted_scope = conn.execute(
            "DELETE FROM alert_rule_geofences WHERE rule_id = %s",
            (uuid.UUID(scoped_rule_b["id"]),),
        )
        assert deleted_scope.rowcount == 0

        # Same-tenant inserts are allowed under the RLS WITH CHECK.
        inserted = conn.execute(
            "INSERT INTO alerts (tenant_id, vehicle_id, rule_id, alert_type, severity, "
            "status, occurred_at, message) "
            "VALUES (%s, %s, %s, 'ignition_on', 'low', 'open', now(), 'Same tenant') "
            "RETURNING id",
            (a_id, uuid.UUID(vehicle_a["id"]), uuid.UUID(rule_a["id"])),
        ).fetchone()
        assert inserted is not None
        assert conn.execute("SELECT count(*) FROM alerts").fetchone()[0] == 2

    # Cross-tenant inserts are blocked by RLS WITH CHECK.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO alert_rules (tenant_id, name, alert_type, vehicle_id) "
                "VALUES (%s, 'Rogue', 'ignition_on', %s)",
                (b_id, uuid.UUID(vehicle_b["id"])),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO alerts (tenant_id, vehicle_id, alert_type, severity, "
                "status, occurred_at, message) "
                "VALUES (%s, %s, 'ignition_on', 'low', 'open', now(), 'Rogue')",
                (b_id, uuid.UUID(vehicle_b["id"])),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO alert_rule_geofences (tenant_id, rule_id, geofence_id) "
                "VALUES (%s, %s, %s)",
                (b_id, uuid.UUID(scoped_rule_b["id"]), uuid.UUID(geofence_b["id"])),
            )

    # Composite tenant foreign keys block mixing tenant A's tenant_id with tenant B rows.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO alert_rules (tenant_id, name, alert_type, vehicle_id) "
                "VALUES (%s, 'Mixed vehicle', 'ignition_on', %s)",
                (a_id, uuid.UUID(vehicle_b["id"])),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO alerts (tenant_id, vehicle_id, alert_type, severity, "
                "status, occurred_at, message) "
                "VALUES (%s, %s, 'ignition_on', 'low', 'open', now(), 'Mixed vehicle')",
                (a_id, uuid.UUID(vehicle_b["id"])),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO alerts (tenant_id, rule_id, alert_type, severity, "
                "status, occurred_at, message) "
                "VALUES (%s, %s, 'ignition_on', 'low', 'open', now(), 'Mixed rule')",
                (a_id, uuid.UUID(rule_b["id"])),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO alert_rule_geofences (tenant_id, rule_id, geofence_id) "
                "VALUES (%s, %s, %s)",
                (a_id, uuid.UUID(scoped_rule_b["id"]), uuid.UUID(geofence_a["id"])),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO alert_rule_geofences (tenant_id, rule_id, geofence_id) "
                "VALUES (%s, %s, %s)",
                (a_id, uuid.UUID(scoped_rule_a["id"]), uuid.UUID(geofence_b["id"])),
            )

    # API isolation and unchanged rows.
    list_a = await _list_alerts(client, headers_a)
    list_b = await _list_alerts(client, headers_b)
    assert [row["id"] for row in list_a.json()["items"]] == [alert_a]
    assert [row["id"] for row in list_b.json()["items"]] == [alert_b]
    assert (
        await client.get(f"/api/v1/alerts/{alert_b}", headers=headers_a)
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/alerts/rules/{rule_b['id']}", headers=headers_a)
    ).status_code == 404
    assert (
        await client.patch(
            f"/api/v1/alerts/rules/{rule_b['id']}",
            json={"name": "Hacked"},
            headers=headers_a,
        )
    ).status_code == 404
    assert fetch_one(
        "SELECT status FROM alerts WHERE id = %s", (uuid.UUID(alert_b),)
    ) == ("open",)
    assert fetch_one(
        "SELECT name FROM alert_rules WHERE id = %s", (uuid.UUID(rule_b["id"]),)
    ) == ("Shared rule name",)
    assert fetch_one("SELECT count(*) FROM alerts") == (2,)
    assert fetch_one("SELECT count(*) FROM alert_rules") == (4,)
    assert fetch_one("SELECT count(*) FROM alert_rule_geofences") == (2,)


async def test_alert_rule_geofence_scope(client, platform_admin):
    company_a, session_a = await _company(
        client, platform_admin, email="geoscope@co.in", name="Geo Scope Co"
    )
    token_a = session_a["access_token"]
    headers_a = bearer(token_a)
    _, session_b = await _company(
        client, platform_admin, email="geoscope-b@co.in", name="Geo Scope B"
    )
    headers_b = bearer(session_b["access_token"])

    zone_a = await _create_geofence(client, headers_a, "Zone A", 12.97, 77.59)
    zone_b = await _create_geofence(client, headers_a, "Zone B", 12.98, 77.60)
    zone_other = await _create_geofence(client, headers_b, "Other Zone", 12.99, 77.61)

    created = await _create_rule(
        client,
        headers_a,
        name="Entry in chosen zones",
        alert_type="geofence_entry",
        geofence_ids=[zone_b["id"], zone_a["id"], zone_b["id"]],
    )
    assert created["geofence_ids"] == [zone_a["id"], zone_b["id"]]
    assert created["geofence_names"] == ["Zone A", "Zone B"]
    assert created["inactive_geofence_ids"] == []

    unscoped = await _create_rule(
        client, headers_a, name="Entry all zones", alert_type="geofence_exit"
    )
    assert unscoped["geofence_ids"] == []
    assert unscoped["geofence_names"] == []

    by_id = await client.get(f"/api/v1/alerts/rules/{created['id']}", headers=headers_a)
    assert by_id.status_code == 200
    assert by_id.json()["geofence_ids"] == [zone_a["id"], zone_b["id"]]
    listed = await client.get("/api/v1/alerts/rules", headers=headers_a)
    listed_scope = {row["id"]: row["geofence_ids"] for row in listed.json()["items"]}
    assert listed_scope[created["id"]] == [zone_a["id"], zone_b["id"]]
    assert listed_scope[unscoped["id"]] == []

    for bad_geofence in (str(uuid.uuid4()), zone_other["id"]):
        missing = await client.post(
            "/api/v1/alerts/rules",
            json={
                "name": f"Bad zone {bad_geofence[:8]}",
                "alert_type": "geofence_entry",
                "geofence_ids": [bad_geofence],
            },
            headers=headers_a,
        )
        assert missing.status_code == 404, missing.text
        assert missing.json()["error"]["code"] == "not_found"

    wrong_type = await client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "Overspeed with zones",
            "alert_type": "overspeed",
            "threshold": {"speed_kmh": 60},
            "geofence_ids": [zone_a["id"]],
        },
        headers=headers_a,
    )
    assert wrong_type.status_code == 400, wrong_type.text
    assert wrong_type.json()["error"]["code"] == "invalid_geofence_scope"

    bad_uuid = await client.post(
        "/api/v1/alerts/rules",
        json={
            "name": "Bad uuid",
            "alert_type": "geofence_entry",
            "geofence_ids": ["not-a-uuid"],
        },
        headers=headers_a,
    )
    assert bad_uuid.status_code == 422

    patched = await client.patch(
        f"/api/v1/alerts/rules/{created['id']}",
        json={"geofence_ids": [zone_b["id"]]},
        headers=headers_a,
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["geofence_ids"] == [zone_b["id"]]
    assert patched.json()["geofence_names"] == ["Zone B"]

    cleared = await client.patch(
        f"/api/v1/alerts/rules/{created['id']}",
        json={"geofence_ids": None},
        headers=headers_a,
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["geofence_ids"] == []

    bad_patch_geofence = await client.patch(
        f"/api/v1/alerts/rules/{created['id']}",
        json={"geofence_ids": [zone_other["id"]]},
        headers=headers_a,
    )
    assert bad_patch_geofence.status_code == 404

    assert (
        await client.patch(
            f"/api/v1/alerts/rules/{created['id']}",
            json={"geofence_ids": [zone_a["id"]]},
            headers=headers_a,
        )
    ).status_code == 200
    blocked_type_change = await client.patch(
        f"/api/v1/alerts/rules/{created['id']}",
        json={"alert_type": "ignition_on"},
        headers=headers_a,
    )
    assert blocked_type_change.status_code == 400
    assert blocked_type_change.json()["error"]["code"] == "invalid_geofence_scope"
    cleared_type_change = await client.patch(
        f"/api/v1/alerts/rules/{created['id']}",
        json={"alert_type": "ignition_on", "geofence_ids": []},
        headers=headers_a,
    )
    assert cleared_type_change.status_code == 200, cleared_type_change.text
    assert cleared_type_change.json()["alert_type"] == "ignition_on"
    assert cleared_type_change.json()["geofence_ids"] == []
    assert fetch_one(
        "SELECT count(*) FROM alert_rule_geofences WHERE rule_id = %s",
        (uuid.UUID(created["id"]),),
    ) == (0,)

