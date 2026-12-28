"""Report endpoint tests."""

from __future__ import annotations

from datetime import date, timedelta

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