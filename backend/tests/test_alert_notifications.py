"""Notification records and delivery log tests: creation, worker, API and RLS."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from app.services.alert_evaluation import evaluate_offline_alerts
from app.services.ingestion_service import ingest_traccar_position
from app.services.notification_service import (
    configured_channels,
    dispatch_pending_notifications,
)
from tests.db_utils import app_connection, fetch_all, fetch_one, owner_dsn
from tests.helpers import (
    bearer,
    create_company_with_admin,
    create_vehicle,
    login_ok,
    register_device,
)

NOW = datetime(2026, 12, 24, 12, 0, 0, tzinfo=timezone.utc)

NOTIFICATION_FIELDS = {
    "id",
    "alert_id",
    "channel",
    "status",
    "attempts",
    "last_error",
    "sent_at",
    "created_at",
    "updated_at",
    "delivery_logs",
}
DELIVERY_LOG_FIELDS = {
    "id",
    "channel",
    "provider",
    "attempt",
    "status",
    "provider_message_id",
    "error",
    "attempted_at",
    "created_at",
}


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
    assign = await client.post(
        f"/api/v1/devices/{device['id']}/assign",
        json={"vehicle_id": vehicle["id"]},
        headers=bearer(token),
    )
    assert assign.status_code == 200, assign.text
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE gps_devices SET traccar_device_id = %s WHERE id = %s",
            (traccar_device_id, uuid.UUID(device["id"])),
        )
    return vehicle, device


async def _create_rule(client, headers, **payload) -> dict:
    response = await client.post("/api/v1/alerts/rules", json=payload, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def _ingest_speed(
    *, position_id: int, traccar_device_id: int, fix_time: datetime
):
    result = await ingest_traccar_position(
        {
            "id": position_id,
            "deviceId": traccar_device_id,
            "fixTime": iso(fix_time),
            "latitude": 12.9716,
            "longitude": 77.5946,
            "speed": 50.0,  # 92.6 km/h
            "attributes": {"ignition": True, "motion": True, "power": True},
        },
        now=fix_time + timedelta(seconds=1),
    )
    assert result.status == "ingested", result
    return result


def _insert_alert(tenant_id: str, *, message: str = "Alert") -> str:
    alert_id = uuid.uuid4()
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO alerts (id, tenant_id, alert_type, severity, status, "
            "occurred_at, message) VALUES (%s, %s, 'overspeed', 'medium', 'open', "
            "now(), %s)",
            (alert_id, uuid.UUID(tenant_id), message),
        )
    return str(alert_id)


def _insert_notification(
    tenant_id: str, alert_id: str, channel: str, *, status: str = "pending"
) -> str:
    notification_id = uuid.uuid4()
    last_error = "seeded failure" if status == "failed" else None
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO notifications (id, tenant_id, alert_id, channel, status, "
            "last_error) VALUES (%s, %s, %s, %s, %s, %s)",
            (
                notification_id,
                uuid.UUID(tenant_id),
                uuid.UUID(alert_id),
                channel,
                status,
                last_error,
            ),
        )
    return str(notification_id)


async def test_new_alerts_create_notifications_and_worker_writes_delivery_logs(
    client, platform_admin
):
    company_a, session_a = await _company(
        client, platform_admin, email="notify-a@co.in", name="Notify A"
    )
    token_a = session_a["access_token"]
    headers_a = bearer(token_a)
    company_b, session_b = await _company(
        client, platform_admin, email="notify-b@co.in", name="Notify B"
    )
    token_b = session_b["access_token"]

    _, device_a = await _vehicle_device(
        client, token_a, registration="KA01NT6001", imei="791111111111111", traccar_device_id=1601
    )
    _, device_b = await _vehicle_device(
        client, token_b, registration="KA01NT6002", imei="792222222222222", traccar_device_id=1602
    )
    await _create_rule(
        client,
        headers_a,
        name="A overspeed",
        alert_type="overspeed",
        severity="high",
        threshold={"speed_kmh": 50},
        cooldown_seconds=0,
    )
    await _create_rule(
        client,
        headers_a,
        name="A offline",
        alert_type="offline",
        threshold={"offline_minutes": 1},
        cooldown_seconds=3600,
    )
    await _create_rule(
        client,
        bearer(token_b),
        name="B overspeed",
        alert_type="overspeed",
        threshold={"speed_kmh": 50},
        cooldown_seconds=0,
    )

    t0 = NOW
    await _ingest_speed(position_id=16001, traccar_device_id=1601, fix_time=t0)
    await _ingest_speed(position_id=16002, traccar_device_id=1602, fix_time=t0)
    # Company A's device then goes offline: the offline worker creates a second
    # alert for A, and it also gets a notification record.
    assert await evaluate_offline_alerts(now=t0 + timedelta(minutes=1)) == 1

    stored = fetch_all(
        "SELECT alert_id, channel, status, attempts, last_error, sent_at "
        "FROM notifications WHERE tenant_id = %s ORDER BY alert_id",
        (uuid.UUID(company_a["id"]),),
    )
    assert len(stored) == 2
    assert {row[0] for row in stored} == {
        row[0]
        for row in fetch_all(
            "SELECT id FROM alerts WHERE tenant_id = %s", (uuid.UUID(company_a["id"]),)
        )
    }
    assert all(
        row[1] == "in_app"
        and row[2] == "pending"
        and row[3] == 0
        and row[4] is None
        and row[5] is None
        for row in stored
    )
    assert fetch_one(
        "SELECT count(*) FROM notifications WHERE tenant_id = %s",
        (uuid.UUID(company_b["id"]),),
    ) == (1,)
    assert fetch_one("SELECT count(*) FROM notification_delivery_logs") == (0,)

    listed = await client.get(
        "/api/v1/alerts", params={"type": "overspeed"}, headers=headers_a
    )
    assert listed.status_code == 200, listed.text
    alert_id = listed.json()["items"][0]["id"]

    before = await client.get(
        f"/api/v1/alerts/{alert_id}/notifications", headers=headers_a
    )
    assert before.status_code == 200, before.text
    body = before.json()
    assert len(body) == 1
    item = body[0]
    assert set(item) == NOTIFICATION_FIELDS
    assert item["alert_id"] == alert_id
    assert item["channel"] == "in_app"
    assert item["status"] == "pending"
    assert item["attempts"] == 0
    assert item["last_error"] is None
    assert item["sent_at"] is None
    assert item["delivery_logs"] == []

    # All company roles can read; other companies and platform admins cannot.
    for role in ("fleet_manager", "dispatcher", "viewer"):
        password = "MemberPass123!"
        invite = await client.post(
            "/api/v1/users/invite",
            json={
                "email": f"{role}@notify.in",
                "role": role,
                "full_name": f"{role} User",
                "password": password,
            },
            headers=headers_a,
        )
        assert invite.status_code == 201, invite.text
        role_session = await login_ok(client, f"{role}@notify.in", password)
        role_response = await client.get(
            f"/api/v1/alerts/{alert_id}/notifications",
            headers=bearer(role_session["access_token"]),
        )
        assert role_response.status_code == 200, role
    assert (
        await client.get(
            f"/api/v1/alerts/{alert_id}/notifications", headers=bearer(token_b)
        )
    ).status_code == 404
    assert (
        await client.get(
            "/api/v1/alerts/" + str(uuid.uuid4()) + "/notifications",
            headers=headers_a,
        )
    ).status_code == 404
    platform_headers = bearer(platform_admin["access_token"])
    forbidden = await client.get(
        f"/api/v1/alerts/{alert_id}/notifications", headers=platform_headers
    )
    assert forbidden.status_code == 403
    assert (
        await client.get(f"/api/v1/alerts/{alert_id}/notifications")
    ).status_code == 401

    # The worker dispatches every pending notification for both companies.
    assert configured_channels() == ("in_app",)
    dispatch_time = t0 + timedelta(minutes=2)
    assert await dispatch_pending_notifications(now=dispatch_time) == 3
    sent_rows = fetch_all(
        "SELECT status, attempts, last_error, sent_at FROM notifications "
        "WHERE tenant_id = %s",
        (uuid.UUID(company_a["id"]),),
    )
    assert len(sent_rows) == 2
    assert all(
        row[0] == "sent"
        and row[1] == 1
        and row[2] is None
        and row[3] == dispatch_time
        for row in sent_rows
    )
    logs = fetch_all(
        "SELECT channel, provider, attempt, status, provider_message_id, error, "
        "attempted_at FROM notification_delivery_logs "
        "WHERE tenant_id = %s ORDER BY notification_id",
        (uuid.UUID(company_a["id"]),),
    )
    assert len(logs) == 2
    assert all(
        row
        == ("in_app", "in_app", 1, "succeeded", None, None, dispatch_time)
        for row in logs
    )

    after = await client.get(
        f"/api/v1/alerts/{alert_id}/notifications", headers=headers_a
    )
    assert after.status_code == 200, after.text
    sent = after.json()[0]
    assert sent["status"] == "sent"
    assert sent["attempts"] == 1
    assert parse_dt(sent["sent_at"]) == dispatch_time
    assert len(sent["delivery_logs"]) == 1
    log = sent["delivery_logs"][0]
    assert set(log) == DELIVERY_LOG_FIELDS
    assert log["channel"] == "in_app"
    assert log["provider"] == "in_app"
    assert log["attempt"] == 1
    assert log["status"] == "succeeded"
    assert log["provider_message_id"] is None
    assert log["error"] is None
    assert parse_dt(log["attempted_at"]) == dispatch_time
    assert log["created_at"] is not None

    # A second dispatch finds nothing pending and writes no extra log.
    assert await dispatch_pending_notifications(now=t0 + timedelta(minutes=3)) == 0
    assert fetch_one("SELECT count(*) FROM notification_delivery_logs") == (3,)

    # An email notification has no provider: the attempt is logged as failed
    # and the notification is never marked sent.
    email_id = _insert_notification(company_a["id"], alert_id, "email")
    email_time = t0 + timedelta(minutes=4)
    assert await dispatch_pending_notifications(now=email_time) == 1
    email_error = "No delivery provider is configured for this channel."
    email_row = fetch_one(
        "SELECT status, attempts, last_error, sent_at FROM notifications "
        "WHERE id = %s",
        (uuid.UUID(email_id),),
    )
    assert email_row == ("failed", 1, email_error, None)
    email_log = fetch_one(
        "SELECT channel, provider, attempt, status, provider_message_id, error, "
        "attempted_at FROM notification_delivery_logs WHERE notification_id = %s",
        (uuid.UUID(email_id),),
    )
    assert email_log == (
        "email",
        "unconfigured",
        1,
        "failed",
        None,
        email_error,
        email_time,
    )
    listed_email = await client.get(
        f"/api/v1/alerts/{alert_id}/notifications", headers=headers_a
    )
    by_channel = {row["channel"]: row for row in listed_email.json()}
    assert set(by_channel) == {"in_app", "email"}
    assert by_channel["email"]["status"] == "failed"
    assert by_channel["email"]["last_error"] == email_error
    assert by_channel["email"]["sent_at"] is None
    assert len(by_channel["email"]["delivery_logs"]) == 1
    assert by_channel["email"]["delivery_logs"][0]["status"] == "failed"
    assert by_channel["email"]["delivery_logs"][0]["error"] == email_error
    assert by_channel["email"]["delivery_logs"][0]["provider"] == "unconfigured"


async def test_notification_tables_use_strict_tenant_rls_and_worker_lookup(
    client, platform_admin
):
    company_a, session_a = await _company(
        client, platform_admin, email="notify-rls-a@co.in", name="Notify RLS A"
    )
    company_b, session_b = await _company(
        client, platform_admin, email="notify-rls-b@co.in", name="Notify RLS B"
    )
    a_id = uuid.UUID(company_a["id"])
    b_id = uuid.UUID(company_b["id"])
    user_a_id = uuid.UUID(session_a["user"]["id"])
    platform_headers = bearer(platform_admin["access_token"])

    alert_a = _insert_alert(company_a["id"], message="A alert")
    alert_b = _insert_alert(company_b["id"], message="B alert")
    notification_a = _insert_notification(company_a["id"], alert_a, "in_app")
    notification_b = _insert_notification(company_b["id"], alert_b, "in_app")
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO notification_delivery_logs (tenant_id, notification_id, "
            "channel, provider, attempt, status, attempted_at) "
            "VALUES (%s, %s, 'in_app', 'in_app', 5, 'succeeded', now())",
            (a_id, uuid.UUID(notification_a)),
        )

    # No context: nothing is visible in either table.
    with app_connection() as conn:
        for table in ("notifications", "notification_delivery_logs"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table

    # Tenant A sees only its own rows; cross-tenant updates affect zero rows.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        assert [
            row[0] for row in conn.execute("SELECT id FROM notifications").fetchall()
        ] == [uuid.UUID(notification_a)]
        assert [
            row[0]
            for row in conn.execute(
                "SELECT notification_id FROM notification_delivery_logs"
            ).fetchall()
        ] == [uuid.UUID(notification_a)]
        updated = conn.execute(
            "UPDATE notifications SET status = 'failed', last_error = 'x' "
            "WHERE id = %s",
            (uuid.UUID(notification_b),),
        )
        assert updated.rowcount == 0

        # Same-tenant inserts are allowed under the RLS WITH CHECK.
        same_alert = conn.execute(
            "INSERT INTO notifications (tenant_id, alert_id, channel) "
            "VALUES (%s, %s, 'sms') RETURNING id",
            (a_id, uuid.UUID(alert_a)),
        ).fetchone()
        assert same_alert is not None
        same_log = conn.execute(
            "INSERT INTO notification_delivery_logs (tenant_id, notification_id, "
            "channel, provider, attempt, status, attempted_at) "
            "VALUES (%s, %s, 'in_app', 'in_app', 2, 'succeeded', now()) RETURNING id",
            (a_id, uuid.UUID(notification_a)),
        ).fetchone()
        assert same_log is not None

    # Cross-tenant inserts are blocked by RLS WITH CHECK.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO notifications (tenant_id, alert_id, channel) "
                "VALUES (%s, %s, 'in_app')",
                (b_id, uuid.UUID(alert_b)),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO notification_delivery_logs (tenant_id, notification_id, "
                "channel, provider, attempt, status, attempted_at) "
                "VALUES (%s, %s, 'in_app', 'in_app', 2, 'succeeded', now())",
                (b_id, uuid.UUID(notification_b)),
            )

    # Composite tenant foreign keys block mixing tenant A with tenant B rows.
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO notifications (tenant_id, alert_id, channel) "
                "VALUES (%s, %s, 'email')",
                (a_id, uuid.UUID(alert_b)),
            )
    with app_connection(tenant_id=a_id, user_id=user_a_id) as conn:
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(
                "INSERT INTO notification_delivery_logs (tenant_id, notification_id, "
                "channel, provider, attempt, status, attempted_at) "
                "VALUES (%s, %s, 'in_app', 'in_app', 2, 'succeeded', now())",
                (a_id, uuid.UUID(notification_b)),
            )

    # The worker lookup lists active companies with pending notifications only.
    with app_connection() as conn:
        rows = conn.execute(
            "SELECT tenant_id FROM app_list_pending_notification_tenants()"
        ).fetchall()
    assert set(row[0] for row in rows) == {a_id, b_id}
    deactivate = await client.post(
        f"/api/v1/companies/{company_b['id']}/deactivate", headers=platform_headers
    )
    assert deactivate.status_code == 200, deactivate.text
    with app_connection() as conn:
        rows = conn.execute(
            "SELECT tenant_id FROM app_list_pending_notification_tenants()"
        ).fetchall()
    assert [row[0] for row in rows] == [a_id]
    # No pending notifications after dispatch returns no tenants.
    assert await dispatch_pending_notifications() == 1
    with app_connection() as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM app_list_pending_notification_tenants()"
            ).fetchone()[0]
            == 0
        )

    functions = fetch_all(
        "SELECT prosecdef, proconfig, proacl::text "
        "FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
        "WHERE n.nspname = 'public' "
        "AND proname = 'app_list_pending_notification_tenants'"
    )
    assert len(functions) == 1
    secdef, config, acl = functions[0]
    assert secdef is True
    assert config is not None and any("search_path" in item for item in config)
    acl_entries = (acl or "{}").strip("{}").split(",")
    assert all(not entry.startswith("=") for entry in acl_entries)
    assert any(entry.startswith("sajo_vts_app=X/") for entry in acl_entries)
