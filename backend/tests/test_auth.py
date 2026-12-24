"""Authentication tests: login, lockout, refresh rotation, logout, /auth/me."""

from __future__ import annotations

from tests.db_utils import fetch_all, fetch_one
from tests.helpers import bearer, create_company_with_admin, login, login_ok

AUTH_LOGIN = "/api/v1/auth/login"
AUTH_REFRESH = "/api/v1/auth/refresh"
AUTH_LOGOUT = "/api/v1/auth/logout"
AUTH_ME = "/api/v1/auth/me"


async def test_login_returns_tokens_and_me(client, platform_admin):
    body = await login_ok(client, platform_admin["email"], platform_admin["password"])
    assert body["token_type"] == "bearer"
    assert body["access_token"]
    assert body["refresh_token"].startswith(body["user"]["id"] + ".")
    assert body["user"]["is_platform_admin"] is True
    assert "platform.companies.create" in body["permissions"]
    assert body["active_company_id"] is None

    me = await client.get(AUTH_ME, headers=bearer(body["access_token"]))
    assert me.status_code == 200, me.text
    me_body = me.json()
    assert me_body["user"]["email"] == platform_admin["email"]
    assert "platform.companies.create" in me_body["permissions"]

    # Refresh tokens are stored hashed, never raw.
    stored = fetch_one("SELECT token_hash FROM refresh_tokens LIMIT 1")
    assert stored is not None
    assert stored[0] != body["refresh_token"]
    assert len(stored[0]) == 64

    history = fetch_all(
        "SELECT result FROM login_history WHERE email_attempted = %s ORDER BY created_at",
        (platform_admin["email"],),
    )
    # One success from the fixture login and one from this test's login.
    assert [row[0] for row in history] == ["success", "success"]


async def test_me_requires_valid_token(client):
    missing = await client.get(AUTH_ME)
    assert missing.status_code == 401
    body = missing.json()["error"]
    assert body["code"] == "missing_token"
    assert body["request_id"]

    invalid = await client.get(AUTH_ME, headers=bearer("not-a-real-token"))
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "invalid_token"


async def test_login_failures_lock_the_account(client, platform_admin):
    await create_company_with_admin(
        client, platform_admin["access_token"], name="Lock Test Co", admin_email="lock@co.in"
    )

    for _ in range(4):
        response = await login(client, "lock@co.in", "WrongPassword123")
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "invalid_credentials"

    fifth = await login(client, "lock@co.in", "WrongPassword123")
    assert fifth.status_code == 429
    assert fifth.json()["error"]["code"] == "account_locked"

    # Even the correct password is rejected while locked.
    blocked = await login(client, "lock@co.in")
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "account_locked"

    failures = fetch_all(
        "SELECT result, failure_reason FROM login_history WHERE email_attempted = %s ORDER BY created_at",
        ("lock@co.in",),
    )
    # Five failed attempts (the 5th locks the account) plus the blocked correct-password try.
    assert [row[0] for row in failures] == ["failed"] * 6
    assert failures[4][1] == "account_locked"
    assert failures[5][1] == "account_locked"

    event = fetch_one("SELECT event_type, severity FROM security_events WHERE event_type = 'account_locked'")
    assert event == ("account_locked", "high")

    locked = fetch_one("SELECT locked_until FROM users WHERE email = %s", ("lock@co.in",))
    assert locked is not None and locked[0] is not None


async def test_unknown_email_does_not_reveal_account_existence(client):
    response = await login(client, "nobody@nowhere.in", "WhateverPass123")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "invalid_credentials"
    row = fetch_one(
        "SELECT result, failure_reason, user_id FROM login_history WHERE email_attempted = %s",
        ("nobody@nowhere.in",),
    )
    assert row == ("failed", "unknown_email", None)


async def test_refresh_rotation_and_reuse_detection(client, platform_admin):
    await create_company_with_admin(
        client, platform_admin["access_token"], name="Refresh Co", admin_email="refresh@co.in"
    )
    first = await login_ok(client, "refresh@co.in")
    old_refresh = first["refresh_token"]

    rotated = await client.post(AUTH_REFRESH, json={"refresh_token": old_refresh})
    assert rotated.status_code == 200, rotated.text
    second = rotated.json()
    new_refresh = second["refresh_token"]
    assert new_refresh != old_refresh
    assert second["active_company_id"] == first["active_company_id"]
    assert "users.invite" in second["permissions"]

    # Reusing the rotated token is treated as theft and revokes the whole family.
    reused = await client.post(AUTH_REFRESH, json={"refresh_token": old_refresh})
    assert reused.status_code == 401
    assert reused.json()["error"]["code"] == "refresh_token_reused"

    # The newest token from that family is now revoked too.
    after_reuse = await client.post(AUTH_REFRESH, json={"refresh_token": new_refresh})
    assert after_reuse.status_code == 401
    assert after_reuse.json()["error"]["code"] == "refresh_token_reused"

    reuse_event = fetch_one(
        "SELECT event_type, severity FROM security_events WHERE event_type = 'refresh_token_reuse'"
    )
    assert reuse_event == ("refresh_token_reuse", "high")

    # A fresh login works and starts a new family.
    third = await login_ok(client, "refresh@co.in")
    ok = await client.post(AUTH_REFRESH, json={"refresh_token": third["refresh_token"]})
    assert ok.status_code == 200

    active_tokens = fetch_one(
        "SELECT count(*) FROM refresh_tokens t JOIN users u ON u.id = t.user_id "
        "WHERE u.email = %s AND t.revoked_at IS NULL AND t.expires_at > now()",
        ("refresh@co.in",),
    )
    assert active_tokens == (1,)


async def test_logout_revokes_refresh_token_family(client, platform_admin):
    await create_company_with_admin(
        client, platform_admin["access_token"], name="Logout Co", admin_email="logout@co.in"
    )
    session = await login_ok(client, "logout@co.in")

    logged_out = await client.post(AUTH_LOGOUT, json={"refresh_token": session["refresh_token"]})
    assert logged_out.status_code == 204

    after = await client.post(AUTH_REFRESH, json={"refresh_token": session["refresh_token"]})
    assert after.status_code == 401

    # Logout is idempotent and does not reveal whether the token existed.
    again = await client.post(AUTH_LOGOUT, json={"refresh_token": session["refresh_token"]})
    assert again.status_code == 204

    invalid = await client.post(AUTH_REFRESH, json={"refresh_token": "not-a-token-value"})
    assert invalid.status_code == 401
    assert invalid.json()["error"]["code"] == "invalid_refresh_token"


async def test_login_with_company_selection_and_wrong_company(client, platform_admin):
    company_a = await create_company_with_admin(
        client, platform_admin["access_token"], name="Alpha Co", admin_email="alpha@co.in"
    )
    company_b = await create_company_with_admin(
        client, platform_admin["access_token"], name="Beta Co", admin_email="beta@co.in"
    )

    wrong = await login(client, "alpha@co.in", company_id=company_b["id"])
    assert wrong.status_code == 403
    assert wrong.json()["error"]["code"] == "no_company_access"

    chosen = await login_ok(client, "alpha@co.in", company_id=company_a["id"])
    assert chosen["active_company_id"] == company_a["id"]
    assert chosen["user"]["is_platform_admin"] is False
    assert "users.invite" in chosen["permissions"]


async def test_login_validation_error_shape(client):
    response = await client.post(AUTH_LOGIN, json={"email": "not-an-email", "password": ""})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    fields = {item["field"] for item in error["details"]}
    assert "email" in fields
    assert "password" in fields
