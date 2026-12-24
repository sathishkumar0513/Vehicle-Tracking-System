"""API helpers shared by tests."""

from __future__ import annotations

from httpx import AsyncClient

DEFAULT_PASSWORD = "StrongPass123!"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def login(client: AsyncClient, email: str, password: str = DEFAULT_PASSWORD, company_id: str | None = None):
    payload: dict[str, object] = {"email": email, "password": password}
    if company_id:
        payload["company_id"] = company_id
    return await client.post("/api/v1/auth/login", json=payload)


async def login_ok(
    client: AsyncClient, email: str, password: str = DEFAULT_PASSWORD, company_id: str | None = None
) -> dict:
    response = await login(client, email, password, company_id)
    assert response.status_code == 200, response.text
    return response.json()


async def create_company_with_admin(
    client: AsyncClient,
    platform_token: str,
    *,
    name: str,
    admin_email: str,
    code: str | None = None,
    admin_password: str = DEFAULT_PASSWORD,
    admin_name: str = "Company Admin",
) -> dict:
    payload: dict[str, object] = {
        "name": name,
        "admin": {
            "email": admin_email,
            "full_name": admin_name,
            "password": admin_password,
        },
    }
    if code:
        payload["code"] = code
    response = await client.post(
        "/api/v1/companies", json=payload, headers=bearer(platform_token)
    )
    assert response.status_code == 201, response.text
    return response.json()
