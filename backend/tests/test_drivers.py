"""Driver management tests."""

from __future__ import annotations

from tests.helpers import bearer, create_company_with_admin, login_ok


async def test_driver_crud_and_permissions(client, platform_admin):
    company = await create_company_with_admin(
        client, platform_admin["access_token"], name="Driver Co", admin_email="driver@co.in"
    )
    session = await login_ok(client, "driver@co.in")
    headers = bearer(session["access_token"])

    created = await client.post(
        "/api/v1/drivers",
        json={"full_name": "Ravi Kumar", "phone": "9999999999", "license_number": "DL01", "status": "active"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    driver_id = created.json()["id"]

    listed = await client.get("/api/v1/drivers", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1

    got = await client.get(f"/api/v1/drivers/{driver_id}", headers=headers)
    assert got.status_code == 200
    assert got.json()["full_name"] == "Ravi Kumar"

    updated = await client.patch(
        f"/api/v1/drivers/{driver_id}",
        json={"status": "inactive", "notes": "On leave"},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["status"] == "inactive"

    archived = await client.delete(f"/api/v1/drivers/{driver_id}", headers=headers)
    assert archived.status_code == 204

    missing = await client.get(f"/api/v1/drivers/{driver_id}", headers=headers)
    assert missing.status_code == 404