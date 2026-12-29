"""Focused tests for report export row limits."""

from __future__ import annotations

import json
import uuid
from datetime import date

import psycopg

from app.core.config import get_settings
from tests.db_utils import owner_dsn
from tests.helpers import bearer, create_company_with_admin, create_vehicle, login_ok


async def _insert_geofence_alert(company_id: str, vehicle_id: str, count: int) -> None:
    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        for _ in range(count):
            conn.execute(
                "INSERT INTO alerts (id, tenant_id, vehicle_id, alert_type, severity, "
                "status, occurred_at, message, details) "
                "VALUES (%s, %s, %s, 'geofence_entry', 'high', 'open', now(), %s, %s::jsonb)",
                (
                    uuid.uuid4(),
                    uuid.UUID(company_id),
                    uuid.UUID(vehicle_id),
                    "Vehicle entered geofence.",
                    json.dumps({"geofence_name": "Zone"}),
                ),
            )


async def test_report_export_fails_with_zero_row_limit(client, platform_admin, monkeypatch):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Row Limit Zero", admin_email="rowlimit0@co.in"
    )
    session = await login_ok(client, "rowlimit0@co.in")
    headers = bearer(session["access_token"])
    vehicle = await create_vehicle(client, session["access_token"], registration_number="KA01RL0001")

    await _insert_geofence_alert(company["id"], vehicle["id"], 1)

    monkeypatch.setattr(get_settings(), "report_export_max_rows", 0)

    today = date.today().isoformat()
    response = await client.post(
        "/api/v1/reports/export",
        json={"report_type": "geofence", "format": "csv", "start_date": today, "end_date": today},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["status"] == "failed"
    assert job["error"] == "Export failed: export exceeds 0 rows"


async def test_report_export_fails_with_one_row_limit(client, platform_admin, monkeypatch):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Row Limit One", admin_email="rowlimit1@co.in"
    )
    session = await login_ok(client, "rowlimit1@co.in")
    headers = bearer(session["access_token"])
    vehicle = await create_vehicle(client, session["access_token"], registration_number="KA01RL0002")

    await _insert_geofence_alert(company["id"], vehicle["id"], 2)

    monkeypatch.setattr(get_settings(), "report_export_max_rows", 1)

    today = date.today().isoformat()
    response = await client.post(
        "/api/v1/reports/export",
        json={"report_type": "geofence", "format": "csv", "start_date": today, "end_date": today},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    job = response.json()
    assert job["status"] == "failed"
    assert job["error"] == "Export failed: export exceeds 1 rows"
