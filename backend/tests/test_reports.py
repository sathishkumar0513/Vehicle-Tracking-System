"""Report endpoint tests."""

from __future__ import annotations

import asyncio
import csv
import io
import json
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import psycopg

from tests.db_utils import owner_dsn
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok



async def test_report_endpoints_basic(client, platform_admin):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Report Co", admin_email="report@co.in"
    )
    session = await login_ok(client, "report@co.in")
    headers = bearer(session["access_token"])

    vehicle = await create_vehicle(client, session["access_token"], registration_number="KA02AB1234")
    vehicle_id = vehicle["id"]

    today = date.today()
    start = today - timedelta(days=7)
    end = today

    distance = await client.get(
        f"/api/v1/reports/distance?start_date={start}&end_date={end}", headers=headers
    )
    assert distance.status_code == 200, distance.text
    assert distance.json() == []

    utilization = await client.get(
        f"/api/v1/reports/fleet-utilization?start_date={start}&end_date={end}", headers=headers
    )
    assert utilization.status_code == 200, utilization.text
    assert utilization.json()["total_vehicles"] == 1

    daily = await client.get(
        f"/api/v1/reports/daily?start_date={start}&end_date={end}&vehicle_id={vehicle_id}", headers=headers
    )
    assert daily.status_code == 200, daily.text


async def test_geofence_report_from_entry_exit_alerts(client, platform_admin):
    company_a = await create_company_with_admin(
        client, platform_admin["access_token"], name="Geo Report Co", admin_email="georeport@co.in"
    )
    session_a = await login_ok(client, "georeport@co.in")
    token_a = session_a["access_token"]
    headers_a = bearer(token_a)
    vehicle_a = await create_vehicle(client, token_a, registration_number="KA03GR1001")

    company_b = await create_company_with_admin(
        client, platform_admin["access_token"], name="Geo Report B", admin_email="georeport-b@co.in"
    )
    session_b = await login_ok(client, "georeport-b@co.in")
    headers_b = bearer(session_b["access_token"])
    vehicle_b = await create_vehicle(
        client, session_b["access_token"], registration_number="KA03GR2001"
    )

    zone_a = uuid.uuid4()
    zone_b = uuid.uuid4()
    now = datetime.now(timezone.utc)

    def insert_alert(
        tenant_id: str,
        *,
        alert_type: str,
        occurred_at: datetime,
        vehicle_id: str | None,
        details: dict,
        message: str,
    ) -> str:
        alert_id = str(uuid.uuid4())
        with psycopg.connect(owner_dsn(), autocommit=True) as conn:
            conn.execute(
                "INSERT INTO alerts (id, tenant_id, vehicle_id, alert_type, severity, "
                "status, occurred_at, message, details) "
                "VALUES (%s, %s, %s, %s, 'high', 'open', %s, %s, %s::jsonb)",
                (
                    uuid.UUID(alert_id),
                    uuid.UUID(tenant_id),
                    uuid.UUID(vehicle_id) if vehicle_id else None,
                    alert_type,
                    occurred_at,
                    message,
                    json.dumps(details),
                ),
            )
        return alert_id

    entry_id = insert_alert(
        company_a["id"],
        alert_type="geofence_entry",
        occurred_at=now - timedelta(minutes=10),
        vehicle_id=vehicle_a["id"],
        details={"geofence_id": str(zone_a), "geofence_name": "Depot A"},
        message="Vehicle entered geofence Depot A.",
    )
    exit_id = insert_alert(
        company_a["id"],
        alert_type="geofence_exit",
        occurred_at=now - timedelta(minutes=5),
        vehicle_id=vehicle_a["id"],
        details={"geofence_id": str(zone_b), "geofence_name": "Depot B"},
        message="Vehicle exited geofence Depot B.",
    )
    insert_alert(
        company_a["id"],
        alert_type="overspeed",
        occurred_at=now - timedelta(minutes=1),
        vehicle_id=vehicle_a["id"],
        details={"speed_kmh": 90},
        message="Speeding",
    )
    insert_alert(
        company_b["id"],
        alert_type="geofence_entry",
        occurred_at=now - timedelta(minutes=2),
        vehicle_id=vehicle_b["id"],
        details={"geofence_id": str(uuid.uuid4()), "geofence_name": "Other"},
        message="Other company entry",
    )

    today = date.today()
    response = await client.get(
        "/api/v1/reports/geofence",
        params={"start_date": today.isoformat(), "end_date": today.isoformat()},
        headers=headers_a,
    )
    assert response.status_code == 200, response.text
    rows = response.json()
    assert [row["alert_id"] for row in rows] == [exit_id, entry_id]
    assert all(row["alert_type"] in ("geofence_entry", "geofence_exit") for row in rows)
    first = rows[0]
    assert set(first) == {
        "alert_id",
        "vehicle_id",
        "registration_number",
        "geofence_id",
        "geofence_name",
        "alert_type",
        "severity",
        "status",
        "occurred_at",
        "message",
    }
    assert first["vehicle_id"] == vehicle_a["id"]
    assert first["registration_number"] == "KA03GR1001"
    assert first["geofence_id"] == str(zone_b)
    assert first["geofence_name"] == "Depot B"
    assert first["alert_type"] == "geofence_exit"
    assert first["severity"] == "high"
    assert first["status"] == "open"
    assert first["message"] == "Vehicle exited geofence Depot B."
    assert rows[1]["geofence_name"] == "Depot A"

    by_geofence = await client.get(
        "/api/v1/reports/geofence",
        params={
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
            "geofence_id": str(zone_a),
        },
        headers=headers_a,
    )
    assert by_geofence.status_code == 200, by_geofence.text
    assert [row["alert_id"] for row in by_geofence.json()] == [entry_id]

    by_vehicle = await client.get(
        "/api/v1/reports/geofence",
        params={
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
            "vehicle_id": vehicle_a["id"],
        },
        headers=headers_a,
    )
    assert by_vehicle.status_code == 200
    assert [row["alert_id"] for row in by_vehicle.json()] == [exit_id, entry_id]

    outside_range = await client.get(
        "/api/v1/reports/geofence",
        params={
            "start_date": (today + timedelta(days=1)).isoformat(),
            "end_date": (today + timedelta(days=2)).isoformat(),
        },
        headers=headers_a,
    )
    assert outside_range.status_code == 200
    assert outside_range.json() == []

    bad_range = await client.get(
        "/api/v1/reports/geofence",
        params={"start_date": today.isoformat(), "end_date": (today - timedelta(days=1)).isoformat()},
        headers=headers_a,
    )
    assert bad_range.status_code == 400
    assert bad_range.json()["error"]["code"] == "invalid_range"

    other_company = await client.get(
        "/api/v1/reports/geofence",
        params={"start_date": today.isoformat(), "end_date": today.isoformat()},
        headers=headers_b,
    )
    assert other_company.status_code == 200
    assert len(other_company.json()) == 1
    assert other_company.json()[0]["registration_number"] == "KA03GR2001"
    assert company_a["id"] != company_b["id"]

    csv_export = await client.post(
        "/api/v1/reports/export",
        json={
            "report_type": "geofence",
            "format": "csv",
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
        },
        headers=headers_a,
    )
    assert csv_export.status_code == 201, csv_export.text
    csv_job = csv_export.json()
    assert csv_job["report_type"] == "geofence"
    assert csv_job["format"] == "csv"
    assert csv_job["download_url"]

    csv_download = await client.get(csv_job["download_url"], headers=headers_a)
    assert csv_download.status_code == 200
    csv_rows = list(csv.DictReader(io.StringIO(csv_download.text)))
    assert [row["alert_id"] for row in csv_rows] == [exit_id, entry_id]
    assert csv_rows[0]["geofence_name"] == "Depot B"
    assert csv_rows[0]["registration_number"] == "KA03GR1001"

    json_export = await client.post(
        "/api/v1/reports/export",
        json={
            "report_type": "geofence",
            "format": "json",
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
            "geofence_id": str(zone_a),
        },
        headers=headers_a,
    )
    assert json_export.status_code == 201, json_export.text
    json_job = json_export.json()
    assert json_job["parameters"]["geofence_id"] == str(zone_a)

    json_download = await client.get(json_job["download_url"], headers=headers_a)
    assert json_download.status_code == 200
    json_rows = json_download.json()
    assert [row["alert_id"] for row in json_rows] == [entry_id]
    assert json_rows[0]["geofence_name"] == "Depot A"

    foreign_download = await client.get(csv_job["download_url"], headers=headers_b)
    assert foreign_download.status_code == 404

    foreign_filter = await client.post(
        "/api/v1/reports/export",
        json={
            "report_type": "geofence",
            "format": "json",
            "start_date": today.isoformat(),
            "end_date": today.isoformat(),
            "geofence_id": str(zone_a),
        },
        headers=headers_b,
    )
    assert foreign_filter.status_code == 201, foreign_filter.text
    foreign_job = foreign_filter.json()
    foreign_rows = await client.get(foreign_job["download_url"], headers=headers_b)
    assert foreign_rows.status_code == 200
    assert foreign_rows.json() == []


async def test_geofence_report_export_filters_by_vehicle(client, platform_admin):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Geo Export Vehicle Co", admin_email="geoexportvehicle@co.in"
    )
    session = await login_ok(client, "geoexportvehicle@co.in")
    token = session["access_token"]
    headers = bearer(token)
    vehicle_a = await create_vehicle(client, token, registration_number="KA03EX3001")
    vehicle_b = await create_vehicle(client, token, registration_number="KA03EX3002")

    now = datetime.now(timezone.utc)

    def insert_alert(alert_type: str, occurred_at: datetime, vehicle_id: str, zone_name: str) -> str:
        alert_id = str(uuid.uuid4())
        with psycopg.connect(owner_dsn(), autocommit=True) as conn:
            conn.execute(
                "INSERT INTO alerts (id, tenant_id, vehicle_id, alert_type, severity, "
                "status, occurred_at, message, details) "
                "VALUES (%s, %s, %s, %s, 'high', 'open', %s, %s, %s::jsonb)",
                (
                    uuid.UUID(alert_id),
                    uuid.UUID(company["id"]),
                    uuid.UUID(vehicle_id),
                    alert_type,
                    occurred_at,
                    f"Vehicle {alert_type} {zone_name}.",
                    json.dumps({"geofence_id": str(uuid.uuid4()), "geofence_name": zone_name}),
                ),
            )
        return alert_id

    alert_a1 = insert_alert("geofence_entry", now - timedelta(minutes=10), vehicle_a["id"], "Depot A")
    alert_b1 = insert_alert("geofence_entry", now - timedelta(minutes=8), vehicle_b["id"], "Depot B")
    alert_a2 = insert_alert("geofence_exit", now - timedelta(minutes=5), vehicle_a["id"], "Depot A")

    today = date.today().isoformat()
    export = await client.post(
        "/api/v1/reports/export",
        json={
            "report_type": "geofence",
            "format": "json",
            "start_date": today,
            "end_date": today,
            "vehicle_id": vehicle_a["id"],
        },
        headers=headers,
    )
    assert export.status_code == 201, export.text
    job = export.json()
    assert job["parameters"]["vehicle_id"] == vehicle_a["id"]
    assert job["download_url"]

    download = await client.get(job["download_url"], headers=headers)
    assert download.status_code == 200
    rows = download.json()
    assert [row["alert_id"] for row in rows] == [alert_a2, alert_a1]
    assert all(row["vehicle_id"] == vehicle_a["id"] for row in rows)
    assert all(row["registration_number"] == "KA03EX3001" for row in rows)
    assert alert_b1 not in {row["alert_id"] for row in rows}


async def test_recent_exports_list_expiry_and_cleanup(client, platform_admin):
    await create_company_with_admin(
        client, platform_admin["access_token"], name="Export History A", admin_email="exphist-a@co.in"
    )
    headers_a = bearer((await login_ok(client, "exphist-a@co.in"))["access_token"])
    await create_company_with_admin(
        client, platform_admin["access_token"], name="Export History B", admin_email="exphist-b@co.in"
    )
    headers_b = bearer((await login_ok(client, "exphist-b@co.in"))["access_token"])

    today = date.today().isoformat()
    payload = {
        "report_type": "geofence",
        "format": "csv",
        "start_date": today,
        "end_date": today,
    }
    export_a = await client.post("/api/v1/reports/export", json=payload, headers=headers_a)
    assert export_a.status_code == 201, export_a.text
    job_a = export_a.json()
    export_b = await client.post("/api/v1/reports/export", json=payload, headers=headers_b)
    assert export_b.status_code == 201, export_b.text
    job_b = export_b.json()

    def export_row(export_id: str) -> tuple | None:
        with psycopg.connect(owner_dsn(), autocommit=True) as conn:
            return conn.execute(
                "SELECT file_path, expires_at FROM report_exports WHERE id = %s",
                (uuid.UUID(export_id),),
            ).fetchone()

    path_a, _ = export_row(job_a["id"])
    path_b, _ = export_row(job_b["id"])
    assert path_a and Path(path_a).exists()
    assert path_b and Path(path_b).exists()

    listed_a = await client.get("/api/v1/reports/exports", headers=headers_a)
    assert listed_a.status_code == 200, listed_a.text
    assert [row["id"] for row in listed_a.json()] == [job_a["id"]]
    assert listed_a.json()[0]["download_url"]
    listed_b = await client.get("/api/v1/reports/exports", headers=headers_b)
    assert [row["id"] for row in listed_b.json()] == [job_b["id"]]
    foreign_download = await client.get(job_a["download_url"], headers=headers_b)
    assert foreign_download.status_code == 404

    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE report_exports SET expires_at = now() - interval '1 hour' WHERE id = %s",
            (uuid.UUID(job_a["id"]),),
        )

    expired_list = await client.get("/api/v1/reports/exports", headers=headers_a)
    assert expired_list.status_code == 200
    assert expired_list.json()[0]["download_url"] is None
    expired_download = await client.get(f"/api/v1/reports/exports/{job_a['id']}/download", headers=headers_a)
    assert expired_download.status_code == 404
    assert expired_download.json()["error"]["code"] == "not_found"

    assert not Path(path_a).exists()
    row_a = export_row(job_a["id"])
    assert row_a is not None
    assert row_a[0] is None

    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE report_exports SET created_at = now() - interval '8 days', "
            "expires_at = now() - interval '8 days' WHERE id = %s",
            (uuid.UUID(job_b["id"]),),
        )
    await client.get("/api/v1/reports/exports", headers=headers_b)
    assert not Path(path_b).exists()
    assert export_row(job_b["id"]) is None

async def test_report_export_failure_message_is_clear(client, platform_admin):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Export Failure Co", admin_email="exportfailure@co.in"
    )
    session = await login_ok(client, "exportfailure@co.in")
    headers = bearer(session["access_token"])

    created = await client.post(
        "/api/v1/reports/export",
        json={"report_type": "geofence", "format": "csv"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    export_id = created.json()["id"]
    job = None
    for _ in range(50):
        response = await client.get(f"/api/v1/reports/exports/{export_id}", headers=headers)
        assert response.status_code == 200, response.text
        job = response.json()
        if job["status"] == "failed":
            break
        await asyncio.sleep(0.1)
    assert job is not None
    assert job["status"] == "failed"
    assert job["error"] == "Export failed: start_date and end_date are required"
    assert job["download_url"] is None


async def test_report_export_retry_succeeds(client, platform_admin):
    import json as _json
    import uuid as _uuid

    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Export Retry Co", admin_email="exportretry@co.in"
    )
    session = await login_ok(client, "exportretry@co.in")
    headers = bearer(session["access_token"])
    token = session["access_token"]

    vehicle = await create_vehicle(client, session["access_token"], registration_number="KA02RT1234")

    today = date.today().isoformat()
    export_id = _uuid.uuid4()
    parameters = {
        "start_date": today,
        "end_date": today,
        "vehicle_id": vehicle["id"],
    }
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "INSERT INTO report_exports "
            "(id, tenant_id, requested_by, report_type, format, parameters, status, error) "
            "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s)",
            (
                export_id,
                _uuid.UUID(company["id"]),
                _uuid.UUID(session["user"]["id"]),
                "geofence",
                "json",
                _json.dumps(parameters),
                "failed",
                "Previous failure",
            ),
        )

    retried = await client.post(
        f"/api/v1/reports/exports/{export_id}/retry", headers=headers
    )
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "completed"

    job = retried.json()
    assert job["status"] == "completed", job.get("error")
    assert job["download_url"]

    downloaded = await client.get(job["download_url"], headers=headers)
    assert downloaded.status_code == 200


async def test_report_export_retry_unknown_type_stays_failed(client, platform_admin):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Export Retry Fail Co", admin_email="exportretryfail@co.in"
    )
    session = await login_ok(client, "exportretryfail@co.in")
    headers = bearer(session["access_token"])

    created = await client.post(
        "/api/v1/reports/export",
        json={"report_type": "geofence", "format": "csv"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    failed = created.json()
    assert failed["status"] == "failed"
    assert failed["error"] == "Export failed: start_date and end_date are required"

    retried = await client.post(
        f"/api/v1/reports/exports/{failed['id']}/retry", headers=headers
    )
    assert retried.status_code == 200, retried.text
    job = retried.json()
    assert job["status"] == "failed"
    assert job["error"] == "Export failed: start_date and end_date are required"


async def test_export_rate_limit_and_quota_are_per_tenant(client, platform_admin):
    from app.core.config import get_settings
    from app.core.rate_limit import export_limiter

    settings = get_settings()
    original_rate = settings.report_export_rate_limit_per_minute
    original_quota = settings.report_export_quota_per_day
    settings.report_export_rate_limit_per_minute = 1
    settings.report_export_quota_per_day = 2
    export_limiter.reset()

    try:
        company_a = await create_company_with_admin(
            client, platform_admin["access_token"], name="Export Rate A", admin_email="export-rate-a@co.in"
        )
        session_a = await login_ok(client, "export-rate-a@co.in")
        headers_a = bearer(session_a["access_token"])

        company_b = await create_company_with_admin(
            client, platform_admin["access_token"], name="Export Rate B", admin_email="export-rate-b@co.in"
        )
        session_b = await login_ok(client, "export-rate-b@co.in")
        headers_b = bearer(session_b["access_token"])

        today = date.today()
        start = (today - timedelta(days=7)).isoformat()
        end = today.isoformat()
        payload = {"report_type": "distance", "format": "json", "start_date": start, "end_date": end}

        first = await client.post("/api/v1/reports/export", json=payload, headers=headers_a)
        assert first.status_code == 201, first.text

        limited = await client.post("/api/v1/reports/export", json=payload, headers=headers_a)
        assert limited.status_code == 429, limited.text

        other_tenant = await client.post("/api/v1/reports/export", json=payload, headers=headers_b)
        assert other_tenant.status_code == 201, other_tenant.text

        # Quota: second successful export for tenant A is allowed, third is blocked.
        export_limiter.reset()
        today = date.today()
        start = (today - timedelta(days=7)).isoformat()
        end = today.isoformat()
        payload = {"report_type": "distance", "format": "json", "start_date": start, "end_date": end}

        third = await client.post("/api/v1/reports/export", json=payload, headers=headers_a)
        assert third.status_code == 201, third.text

        quota_blocked = await client.post("/api/v1/reports/export", json=payload, headers=headers_a)
        assert quota_blocked.status_code == 429, quota_blocked.text
    finally:
        settings.report_export_rate_limit_per_minute = original_rate
        settings.report_export_quota_per_day = original_quota
        export_limiter.reset()


async def test_export_quota_counts_only_completed_exports(client, platform_admin):
    from app.core.config import get_settings
    from app.core.rate_limit import export_limiter

    settings = get_settings()
    original_rate = settings.report_export_rate_limit_per_minute
    original_quota = settings.report_export_quota_per_day
    settings.report_export_rate_limit_per_minute = 100
    settings.report_export_quota_per_day = 1
    export_limiter.reset()

    try:
        company = await create_company_with_admin(
            client, platform_admin["access_token"], name="Export Failed Quota", admin_email="export-failed-quota@co.in"
        )
        tenant_id = company["id"]

        with psycopg.connect(owner_dsn(), autocommit=True) as conn:
            row = conn.execute(
                "SELECT id FROM users WHERE email = %s", ("export-failed-quota@co.in",)
            ).fetchone()
        requested_by = row[0]

        # Insert a failed export row directly so it must not count toward the quota.
        with psycopg.connect(owner_dsn(), autocommit=True) as conn:
            conn.execute(
                "INSERT INTO report_exports (id, tenant_id, requested_by, report_type, format, "
                "parameters, status, created_at) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, now())",
                (
                    uuid.uuid4(),
                    uuid.UUID(tenant_id),
                    requested_by,
                    "distance",
                    "json",
                    "{}",
                    "failed",
                ),
            )

        session = await login_ok(client, "export-failed-quota@co.in")
        headers = bearer(session["access_token"])

        today = date.today()
        start = (today - timedelta(days=7)).isoformat()
        end = today.isoformat()
        payload = {"report_type": "distance", "format": "json", "start_date": start, "end_date": end}

        first = await client.post("/api/v1/reports/export", json=payload, headers=headers)
        assert first.status_code == 201, first.text
        assert first.json()["status"] == "completed", first.text

        blocked = await client.post("/api/v1/reports/export", json=payload, headers=headers)
        assert blocked.status_code == 429, blocked.text
    finally:
        settings.report_export_rate_limit_per_minute = original_rate
        settings.report_export_quota_per_day = original_quota
        export_limiter.reset()
