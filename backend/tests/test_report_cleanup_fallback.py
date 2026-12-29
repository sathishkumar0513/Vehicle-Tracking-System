"""Focused tests for the fallback report export cleanup job."""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from pathlib import Path

import psycopg

from tests.db_utils import owner_dsn
from tests.helpers import bearer, create_company_with_admin, login_ok


async def test_fallback_cleanup_removes_expired_files_and_old_rows_across_tenants(
    client, platform_admin
):
    company_a = await create_company_with_admin(
        client, platform_admin["access_token"], name="Cleanup A", admin_email="cleanup-a@co.in"
    )
    company_b = await create_company_with_admin(
        client, platform_admin["access_token"], name="Cleanup B", admin_email="cleanup-b@co.in"
    )
    session_a = await login_ok(client, "cleanup-a@co.in")
    session_b = await login_ok(client, "cleanup-b@co.in")
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    today = date.today().isoformat()
    payload = {
        "report_type": "geofence",
        "format": "csv",
        "start_date": today,
        "end_date": today,
    }
    export_a = await client.post("/api/v1/reports/export", json=payload, headers=headers_a)
    export_b = await client.post("/api/v1/reports/export", json=payload, headers=headers_b)
    assert export_a.status_code == 201, export_a.text
    assert export_b.status_code == 201, export_b.text
    job_a_id = export_a.json()["id"]
    job_b_id = export_b.json()["id"]

    def export_row(export_id: str):
        with psycopg.connect(owner_dsn(), autocommit=True) as conn:
            return conn.execute(
                "SELECT file_path FROM report_exports WHERE id = %s",
                (uuid.UUID(export_id),),
            ).fetchone()

    path_a = export_row(job_a_id)[0]
    path_b = export_row(job_b_id)[0]
    assert path_a and Path(path_a).exists()
    assert path_b and Path(path_b).exists()

    with psycopg.connect(owner_dsn(), autocommit=True) as conn:
        conn.execute(
            "UPDATE report_exports SET expires_at = now() - interval '1 hour' WHERE id = %s",
            (uuid.UUID(job_a_id),),
        )
        conn.execute(
            "UPDATE report_exports SET created_at = now() - interval '8 days', "
            "expires_at = now() - interval '8 days' WHERE id = %s",
            (uuid.UUID(job_b_id),),
        )

    from app.workers.report_worker import _cleanup_all_exports

    result = await _cleanup_all_exports()
    assert result["files_removed"] >= 1
    assert result["rows_deleted"] >= 1

    assert not Path(path_a).exists()
    assert not Path(path_b).exists()
    assert export_row(job_a_id) is not None
    assert export_row(job_a_id)[0] is None
    assert export_row(job_b_id) is None
