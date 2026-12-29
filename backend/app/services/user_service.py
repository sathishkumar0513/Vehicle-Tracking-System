"""Company user and membership management services."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import apply_db_context
from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.core.security import hash_password
from app.models.identity import Membership, Role, User
from app.permissions.catalog import ROLE_COMPANY_ADMIN, TENANT_ROLE_CODES
from app.repositories import audit as audit_repo
from app.repositories import identity as repo
from app.schemas.user import CompanyUserRead, UserInviteRequest, UserUpdateRequest


def _to_read(membership: Membership, user: User, role: Role) -> CompanyUserRead:
    return CompanyUserRead(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        phone=user.phone,
        is_active=user.is_active,
        membership_id=membership.id,
        role=role.code,
        status=membership.status,
        joined_at=membership.joined_at,
        last_login_at=user.last_login_at,
    )


async def list_company_users(session: AsyncSession, tenant_id: uuid.UUID) -> list[CompanyUserRead]:
    rows = await repo.get_tenant_memberships(session, tenant_id=tenant_id)
    return [_to_read(membership, user, role) for membership, user, role in rows]


async def invite_user(
    session: AsyncSession,
    payload: UserInviteRequest,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    actor_is_platform_admin: bool,
    meta: RequestMeta,
) -> CompanyUserRead:
    role_code = payload.role
    if role_code not in TENANT_ROLE_CODES:
        raise api_error(400, "invalid_role", "This role cannot be assigned to a company user.")
    role = await repo.get_role_by_code(session, role_code)
    if role is None:
        raise api_error(400, "invalid_role", "Unknown role.")

    email = str(payload.email).strip().lower()
    now = datetime.now(timezone.utc)

    # login_email context allows finding an existing global user by email;
    # otherwise users from other companies stay hidden by RLS.
    await apply_db_context(
        session,
        tenant_id=tenant_id,
        user_id=actor_user_id,
        is_platform_admin=actor_is_platform_admin,
        login_email=email,
    )
    user = await repo.get_user_by_email(session, email)

    if user is not None:
        if not user.is_active or user.deleted_at is not None:
            raise api_error(409, "user_inactive", "A user with this email is inactive.")
        existing = await repo.get_tenant_membership(
            session, tenant_id=tenant_id, user_id=user.id, include_removed=True
        )
        if existing is not None:
            raise api_error(409, "already_member", "This user already belongs to the company.")
    else:
        missing = []
        if not payload.full_name:
            missing.append({"field": "full_name", "issue": "Required for a new user."})
        if not payload.password:
            missing.append({"field": "password", "issue": "Required for a new user."})
        if missing:
            raise api_error(
                400, "validation_error", "New users need a full name and password.", details=missing
            )
        user = User(
            email=email,
            password_hash=hash_password(payload.password),
            full_name=payload.full_name.strip(),
            phone=payload.phone,
            is_active=True,
        )
        session.add(user)
        await session.flush()

    membership = Membership(
        tenant_id=tenant_id,
        user_id=user.id,
        role_id=role.id,
        status="active",
        invited_by=actor_user_id,
        joined_at=now,
    )
    session.add(membership)
    await session.flush()

    await apply_db_context(
        session,
        tenant_id=tenant_id,
        user_id=actor_user_id,
        is_platform_admin=actor_is_platform_admin,
    )
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="membership.create",
        resource_type="membership",
        resource_id=str(membership.id),
        after={"email": email, "role": role.code, "status": membership.status},
        meta=meta,
    )
    return _to_read(membership, user, role)


async def update_user(
    session: AsyncSession,
    target_user_id: uuid.UUID,
    payload: UserUpdateRequest,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> CompanyUserRead:
    row = await repo.get_tenant_membership(session, tenant_id=tenant_id, user_id=target_user_id)
    if row is None:
        raise api_error(404, "not_found", "User not found in this company.")
    membership, user, role = row

    before = {
        "role": role.code,
        "status": membership.status,
        "full_name": user.full_name,
        "phone": user.phone,
    }
    changes = payload.model_dump(exclude_unset=True)

    if changes.get("role") is not None:
        new_role_code = changes["role"]
        if new_role_code not in TENANT_ROLE_CODES:
            raise api_error(400, "invalid_role", "This role cannot be assigned to a company user.")
        if new_role_code != role.code:
            if role.code == ROLE_COMPANY_ADMIN and membership.status == "active":
                other_admins = await repo.count_active_company_admins(session, tenant_id=tenant_id, exclude_user_id=user.id
                )
                if other_admins == 0:
                    raise api_error(
                        409,
                        "last_company_admin",
                        "The company must keep at least one active Company Admin.",
                    )
            new_role = await repo.get_role_by_code(session, new_role_code)
            if new_role is None:
                raise api_error(400, "invalid_role", "Unknown role.")
            membership.role_id = new_role.id
            role = new_role

    if changes.get("status") is not None:
        new_status = changes["status"]
        if new_status != membership.status:
            if (
                new_status != "active"
                and role.code == ROLE_COMPANY_ADMIN
                and membership.status == "active"
            ):
                other_admins = await repo.count_active_company_admins(session, tenant_id=tenant_id, exclude_user_id=user.id
                )
                if other_admins == 0:
                    raise api_error(
                        409,
                        "last_company_admin",
                        "The company must keep at least one active Company Admin.",
                    )
            if user.id == actor_user_id and new_status != "active":
                raise api_error(
                    400, "cannot_suspend_self", "You cannot suspend your own membership."
                )
            membership.status = new_status

    if changes.get("full_name") is not None:
        user.full_name = changes["full_name"].strip()
    if changes.get("phone") is not None:
        user.phone = changes["phone"]

    await session.flush()
    after = {
        "role": role.code,
        "status": membership.status,
        "full_name": user.full_name,
        "phone": user.phone,
    }
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="membership.update",
        resource_type="membership",
        resource_id=str(membership.id),
        before=before,
        after=after,
        meta=meta,
    )
    return _to_read(membership, user, role)


async def remove_user(
    session: AsyncSession,
    target_user_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> None:
    row = await repo.get_tenant_membership(session, tenant_id=tenant_id, user_id=target_user_id)
    if row is None:
        raise api_error(404, "not_found", "User not found in this company.")
    membership, user, role = row

    if user.id == actor_user_id:
        raise api_error(400, "cannot_remove_self", "You cannot remove your own membership.")

    if role.code == ROLE_COMPANY_ADMIN and membership.status == "active":
        other_admins = await repo.count_active_company_admins(session, tenant_id=tenant_id, exclude_user_id=user.id
        )
        if other_admins == 0:
            raise api_error(
                409,
                "last_company_admin",
                "The company must keep at least one active Company Admin.",
            )

    now = datetime.now(timezone.utc)
    membership.status = "removed"
    membership.deleted_at = now
    await session.flush()
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="membership.remove",
        resource_type="membership",
        resource_id=str(membership.id),
        before={"email": user.email, "role": role.code, "status": "active"},
        after={"status": "removed"},
        meta=meta,
    )
