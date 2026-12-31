"""Company users, memberships, role permissions and tenant isolation tests."""

from __future__ import annotations

from tests.helpers import bearer, create_company_with_admin, login, login_ok


async def test_invite_list_update_and_remove_user(client, platform_admin):
    await create_company_with_admin(
        client, platform_admin["access_token"], name="Team Co", admin_email="admin@team.in"
    )
    admin_session = await login_ok(client, "admin@team.in")
    admin_headers = bearer(admin_session["access_token"])

    invite = await client.post(
        "/api/v1/users/invite",
        json={
            "email": "viewer@team.in",
            "role": "viewer",
            "full_name": "Vera Viewer",
            "password": "ViewerPass123!",
        },
        headers=admin_headers,
    )
    assert invite.status_code == 201, invite.text
    viewer_id = invite.json()["user_id"]
    assert invite.json()["role"] == "viewer"

    listed = await client.get("/api/v1/users", headers=admin_headers)
    assert listed.status_code == 200
    assert {row["email"] for row in listed.json()} == {"admin@team.in", "viewer@team.in"}

    # Viewer logs in and gets read-only permissions.
    viewer_session = await login_ok(client, "viewer@team.in", "ViewerPass123!")
    viewer_headers = bearer(viewer_session["access_token"])
    assert viewer_session["permissions"] == [
        "alerts.read",
        "cctv.read",
        "reports.read",
        "tracking.read",
        "trips.read",
        "vehicles.read",
    ]
    denied = await client.get("/api/v1/users", headers=viewer_headers)
    assert denied.status_code == 403

    roles_denied = await client.get("/api/v1/roles", headers=viewer_headers)
    assert roles_denied.status_code == 403

    # Company admin can view assignable roles, never super_admin.
    roles = await client.get("/api/v1/roles", headers=admin_headers)
    assert roles.status_code == 200
    role_codes = {role["code"] for role in roles.json()}
    assert role_codes == {"company_admin", "fleet_manager", "dispatcher", "viewer"}
    company_admin_perms = next(role["permissions"] for role in roles.json() if role["code"] == "company_admin")
    assert "users.invite" in company_admin_perms
    assert "platform.companies.create" not in company_admin_perms

    # Cannot assign platform role or invite the same user twice.
    bad_role = await client.post(
        "/api/v1/users/invite",
        json={"email": "boss@team.in", "role": "super_admin", "full_name": "Boss", "password": "BossPass1234!"},
        headers=admin_headers,
    )
    assert bad_role.status_code == 400
    assert bad_role.json()["error"]["code"] == "invalid_role"

    duplicate = await client.post(
        "/api/v1/users/invite",
        json={"email": "viewer@team.in", "role": "dispatcher"},
        headers=admin_headers,
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "already_member"

    new_user_missing_password = await client.post(
        "/api/v1/users/invite",
        json={"email": "new@team.in", "role": "dispatcher", "full_name": "New User"},
        headers=admin_headers,
    )
    assert new_user_missing_password.status_code == 400
    assert new_user_missing_password.json()["error"]["code"] == "validation_error"

    # Update viewer to dispatcher and change name.
    updated = await client.patch(
        f"/api/v1/users/{viewer_id}",
        json={"role": "dispatcher", "full_name": "Vera Dispatcher"},
        headers=admin_headers,
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["role"] == "dispatcher"
    assert updated.json()["full_name"] == "Vera Dispatcher"

    # Remove viewer; the old access token stops working immediately.
    removed = await client.delete(f"/api/v1/users/{viewer_id}", headers=admin_headers)
    assert removed.status_code == 204
    after_removal = await client.get("/api/v1/auth/me", headers=viewer_headers)
    assert after_removal.status_code == 403
    assert after_removal.json()["error"]["code"] == "membership_inactive"


async def test_last_company_admin_protection(client, platform_admin):
    await create_company_with_admin(
        client, platform_admin["access_token"], name="Guard Co", admin_email="guard@co.in"
    )
    admin_session = await login_ok(client, "guard@co.in")
    admin_headers = bearer(admin_session["access_token"])
    admin_id = admin_session["user"]["id"]

    demote_self = await client.patch(
        f"/api/v1/users/{admin_id}", json={"role": "viewer"}, headers=admin_headers
    )
    assert demote_self.status_code == 409
    assert demote_self.json()["error"]["code"] == "last_company_admin"

    suspend_self = await client.patch(
        f"/api/v1/users/{admin_id}", json={"status": "suspended"}, headers=admin_headers
    )
    assert suspend_self.status_code == 409
    assert suspend_self.json()["error"]["code"] == "last_company_admin"

    remove_self = await client.delete(f"/api/v1/users/{admin_id}", headers=admin_headers)
    assert remove_self.status_code == 400
    assert remove_self.json()["error"]["code"] == "cannot_remove_self"

    # With a second admin, the first can step down.
    second = await client.post(
        "/api/v1/users/invite",
        json={
            "email": "guard2@co.in",
            "role": "company_admin",
            "full_name": "Second Admin",
            "password": "SecondPass123!",
        },
        headers=admin_headers,
    )
    assert second.status_code == 201, second.text

    stepped_down = await client.patch(
        f"/api/v1/users/{admin_id}", json={"role": "viewer"}, headers=admin_headers
    )
    assert stepped_down.status_code == 200
    assert stepped_down.json()["role"] == "viewer"

    # The former admin's existing token now carries viewer permissions.
    users_after = await client.get("/api/v1/users", headers=admin_headers)
    assert users_after.status_code == 403

    second_session = await login_ok(client, "guard2@co.in", "SecondPass123!")
    second_headers = bearer(second_session["access_token"])
    blocked = await client.patch(
        f"/api/v1/users/{admin_id}", json={"status": "suspended"}, headers=second_headers
    )
    assert blocked.status_code == 200
    assert blocked.json()["status"] == "suspended"

    # Suspended user cannot use the API or refresh.
    me = await client.get("/api/v1/auth/me", headers=admin_headers)
    assert me.status_code == 403
    assert me.json()["error"]["code"] == "membership_inactive"


async def test_cross_tenant_user_management_is_hidden(client, platform_admin):
    await create_company_with_admin(
        client, platform_admin["access_token"], name="Isolation A", admin_email="isoa@co.in"
    )
    await create_company_with_admin(
        client, platform_admin["access_token"], name="Isolation B", admin_email="isob@co.in"
    )
    session_a = await login_ok(client, "isoa@co.in")
    session_b = await login_ok(client, "isob@co.in")
    headers_a = bearer(session_a["access_token"])
    headers_b = bearer(session_b["access_token"])

    invited = await client.post(
        "/api/v1/users/invite",
        json={
            "email": "worker@isoa.in",
            "role": "dispatcher",
            "full_name": "Worker A",
            "password": "WorkerPass123!",
        },
        headers=headers_a,
    )
    assert invited.status_code == 201
    worker_id = invited.json()["user_id"]

    # Company B cannot see or modify Company A's users.
    list_b = await client.get("/api/v1/users", headers=headers_b)
    assert list_b.status_code == 200
    assert [row["email"] for row in list_b.json()] == ["isob@co.in"]

    patch_b = await client.patch(
        f"/api/v1/users/{worker_id}", json={"role": "viewer"}, headers=headers_b
    )
    assert patch_b.status_code == 404

    delete_b = await client.delete(f"/api/v1/users/{worker_id}", headers=headers_b)
    assert delete_b.status_code == 404

    # Company B cannot promote A's user to its own admin via role change on own users either.
    own_b_admin = session_b["user"]["id"]
    self_promote_attempt = await client.patch(
        f"/api/v1/users/{own_b_admin}", json={"role": "super_admin"}, headers=headers_b
    )
    assert self_promote_attempt.status_code == 400
    assert self_promote_attempt.json()["error"]["code"] == "invalid_role"


async def test_user_can_belong_to_two_companies_and_select_company(client, platform_admin):
    company_a = await create_company_with_admin(
        client, platform_admin["access_token"], name="Multi A", admin_email="multi@co.in"
    )
    company_b = await create_company_with_admin(
        client, platform_admin["access_token"], name="Multi B", admin_email="adminb@multi.in"
    )
    session_b = await login_ok(client, "adminb@multi.in")
    headers_b = bearer(session_b["access_token"])

    # Invite the existing user from Company A into Company B as viewer.
    added = await client.post(
        "/api/v1/users/invite",
        json={"email": "multi@co.in", "role": "viewer"},
        headers=headers_b,
    )
    assert added.status_code == 201, added.text
    assert added.json()["role"] == "viewer"

    default_login = await login_ok(client, "multi@co.in")
    assert default_login["active_company_id"] == company_a["id"]
    assert len(default_login["memberships"]) == 2

    selected_b = await login_ok(client, "multi@co.in", company_id=company_b["id"])
    assert selected_b["active_company_id"] == company_b["id"]
    assert "vehicles.read" in selected_b["permissions"]
    assert "users.invite" not in selected_b["permissions"]

    users_b = await client.get("/api/v1/users", headers=bearer(selected_b["access_token"]))
    assert users_b.status_code == 403
