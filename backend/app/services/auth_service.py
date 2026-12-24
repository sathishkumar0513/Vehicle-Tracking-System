"""Authentication: login, refresh rotation, logout and /auth/me."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import apply_db_context
from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.core.security import (
    TokenError,
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    parse_refresh_token_user_id,
    password_needs_rehash,
    verify_password,
)
from app.models.identity import Company, Membership, RefreshToken, Role, User
from app.repositories import audit as audit_repo
from app.repositories import identity as repo
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    LogoutRequest,
    MembershipSummary,
    MeResponse,
    RefreshRequest,
    UserMe,
)


def _summaries(rows: list[tuple[Membership, Company, Role]]) -> list[MembershipSummary]:
    return [
        MembershipSummary(
            company_id=company.id,
            company_name=company.name,
            company_code=company.code,
            company_status=company.status,
            membership_id=membership.id,
            role=role.code,
            status=membership.status,
        )
        for membership, company, role in rows
    ]


async def _membership_rows(
    session: AsyncSession, user_id: uuid.UUID
) -> list[tuple[Membership, Company, Role]]:
    rows = await repo.get_user_memberships(session, user_id)
    # Only active memberships in non-deleted companies count as usable access.
    return [
        (m, c, r)
        for m, c, r in rows
        if m.status == "active" and m.deleted_at is None and c.deleted_at is None
    ]


async def compute_permissions(
    session: AsyncSession, *, role_code: str | None, is_platform_admin: bool
) -> list[str]:
    permissions: set[str] = set()
    if role_code:
        permissions.update(await repo.list_permission_codes_for_role(session, role_code))
    if is_platform_admin:
        permissions.update(await repo.list_permission_codes_for_role(session, "super_admin"))
    return sorted(permissions)


async def login(session: AsyncSession, payload: LoginRequest, meta: RequestMeta) -> AuthResponse:
    settings = get_settings()
    email = str(payload.email).strip().lower()
    now = datetime.now(timezone.utc)

    # RLS: only the row with this email is visible while the login is checked.
    await apply_db_context(session, login_email=email)
    user = await repo.get_user_by_email(session, email)

    if user is None:
        await audit_repo.add_login_history_independent(
            email_attempted=email, result="failed", failure_reason="unknown_email", meta=meta
        )
        raise api_error(401, "invalid_credentials", "Invalid email or password.")

    if not user.is_active or user.deleted_at is not None:
        await audit_repo.add_login_history_independent(
            user_id=user.id,
            email_attempted=email,
            result="failed",
            failure_reason="inactive_user",
            meta=meta,
        )
        raise api_error(401, "invalid_credentials", "Invalid email or password.")

    if user.locked_until is not None and user.locked_until > now:
        await audit_repo.add_login_history_independent(
            user_id=user.id,
            email_attempted=email,
            result="failed",
            failure_reason="account_locked",
            meta=meta,
        )
        raise api_error(429, "account_locked", "Too many failed attempts. Try again later.")

    if not verify_password(user.password_hash, payload.password):
        user.failed_login_count += 1
        reason = "invalid_password"
        locked_now = False
        if user.failed_login_count >= settings.login_max_failed_attempts:
            user.locked_until = now + timedelta(minutes=settings.login_lockout_minutes)
            user.failed_login_count = 0
            reason = "account_locked"
            locked_now = True
        await audit_repo.add_login_history(
            session,
            user_id=user.id,
            email_attempted=email,
            result="failed",
            failure_reason=reason,
            meta=meta,
        )
        if locked_now:
            await audit_repo.add_security_event(
                session,
                event_type="account_locked",
                severity="high",
                user_id=user.id,
                details={"email": email, "lockout_minutes": settings.login_lockout_minutes},
                meta=meta,
            )
        # Persist failed attempt/lockout even though this request ends in 401/429.
        await session.commit()
        if locked_now:
            raise api_error(429, "account_locked", "Too many failed attempts. Try again later.")
        raise api_error(401, "invalid_credentials", "Invalid email or password.")

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now

    # Authenticated user context. Platform-admin flag is taken from the database row.
    await apply_db_context(session, user_id=user.id, is_platform_admin=user.is_platform_admin)
    membership_rows = await _membership_rows(session, user.id)
    summaries = _summaries(membership_rows)

    selected: tuple[Membership, Company, Role] | None = None
    if payload.company_id is not None:
        selected = next((row for row in membership_rows if row[1].id == payload.company_id), None)
        if selected is None:
            raise api_error(403, "no_company_access", "You do not have access to the selected company.")
        if selected[1].status != "active":
            raise api_error(403, "company_inactive", "This company is not active.")
    else:
        selected = next((row for row in membership_rows if row[1].status == "active"), None)

    if selected is None and not user.is_platform_admin:
        raise api_error(403, "no_active_company", "No active company membership.")

    active_company_id: uuid.UUID | None = None
    role_code: str | None = None
    if selected is not None:
        membership, company, role = selected
        active_company_id = company.id
        role_code = role.code
        await apply_db_context(
            session,
            tenant_id=company.id,
            user_id=user.id,
            is_platform_admin=user.is_platform_admin,
        )

    permissions = await compute_permissions(
        session, role_code=role_code, is_platform_admin=user.is_platform_admin
    )

    raw_refresh, refresh_hash = generate_refresh_token(user.id)
    session.add(
        RefreshToken(
            user_id=user.id,
            tenant_id=active_company_id,
            token_hash=refresh_hash,
            family_id=uuid.uuid4(),
            expires_at=now + timedelta(days=settings.jwt_refresh_token_days),
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
        )
    )
    access_token, expires_in = create_access_token(
        settings,
        user_id=user.id,
        tenant_id=active_company_id,
        membership_id=selected[0].id if selected else None,
        role=role_code,
        is_platform_admin=user.is_platform_admin,
        now=now,
    )
    await audit_repo.add_login_history(
        session,
        tenant_id=active_company_id,
        user_id=user.id,
        email_attempted=email,
        result="success",
        meta=meta,
    )
    await session.flush()

    return AuthResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=expires_in,
        user=UserMe.model_validate(user),
        memberships=summaries,
        active_company_id=active_company_id,
        permissions=permissions,
    )


async def refresh(session: AsyncSession, payload: RefreshRequest, meta: RequestMeta) -> AuthResponse:
    settings = get_settings()
    raw = payload.refresh_token
    user_id = parse_refresh_token_user_id(raw)
    if user_id is None:
        await audit_repo.add_security_event_independent(
            event_type="refresh_token_invalid", severity="low", meta=meta
        )
        raise api_error(401, "invalid_refresh_token", "Refresh token is invalid. Please sign in again.")

    now = datetime.now(timezone.utc)
    await apply_db_context(session, user_id=user_id)
    token = await repo.get_refresh_token_by_hash(session, hash_refresh_token(raw))
    if token is None or token.user_id != user_id:
        await audit_repo.add_security_event_independent(
            event_type="refresh_token_invalid", severity="low", user_id=user_id, meta=meta
        )
        raise api_error(401, "invalid_refresh_token", "Refresh token is invalid. Please sign in again.")

    if token.revoked_at is not None:
        # Reuse of a rotated token: revoke the entire token family.
        await session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        await audit_repo.add_security_event(
            session,
            event_type="refresh_token_reuse",
            severity="high",
            tenant_id=token.tenant_id,
            user_id=user_id,
            details={"family_id": str(token.family_id)},
            meta=meta,
        )
        await session.commit()
        raise api_error(
            401, "refresh_token_reused", "Refresh token is no longer valid. Please sign in again."
        )

    if token.expires_at <= now:
        raise api_error(401, "refresh_token_expired", "Refresh token has expired. Please sign in again.")

    user = await repo.get_user_by_id(session, user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        raise api_error(401, "invalid_refresh_token", "Refresh token is invalid. Please sign in again.")

    await apply_db_context(session, user_id=user.id, is_platform_admin=user.is_platform_admin)
    membership_rows = await _membership_rows(session, user.id)
    summaries = _summaries(membership_rows)

    selected: tuple[Membership, Company, Role] | None = None
    if token.tenant_id is not None:
        selected = next((row for row in membership_rows if row[1].id == token.tenant_id), None)
        if selected is None:
            raise api_error(403, "membership_inactive", "Your membership in this company is not active.")
        if selected[1].status != "active":
            raise api_error(403, "company_inactive", "This company is not active.")
        await apply_db_context(
            session,
            tenant_id=selected[1].id,
            user_id=user.id,
            is_platform_admin=user.is_platform_admin,
        )
    elif not user.is_platform_admin:
        raise api_error(401, "invalid_refresh_token", "Refresh token is invalid. Please sign in again.")

    active_company_id = selected[1].id if selected else None
    role_code = selected[2].code if selected else None
    permissions = await compute_permissions(
        session, role_code=role_code, is_platform_admin=user.is_platform_admin
    )

    new_raw, new_hash = generate_refresh_token(user.id)
    new_id = uuid.uuid4()
    session.add(
        RefreshToken(
            id=new_id,
            user_id=user.id,
            tenant_id=active_company_id,
            token_hash=new_hash,
            family_id=token.family_id,
            expires_at=now + timedelta(days=settings.jwt_refresh_token_days),
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
        )
    )
    await session.flush()
    token.revoked_at = now
    token.replaced_by = new_id
    await session.flush()

    access_token, expires_in = create_access_token(
        settings,
        user_id=user.id,
        tenant_id=active_company_id,
        membership_id=selected[0].id if selected else None,
        role=role_code,
        is_platform_admin=user.is_platform_admin,
        now=now,
    )
    return AuthResponse(
        access_token=access_token,
        refresh_token=new_raw,
        expires_in=expires_in,
        user=UserMe.model_validate(user),
        memberships=summaries,
        active_company_id=active_company_id,
        permissions=permissions,
    )


async def logout(session: AsyncSession, payload: LogoutRequest) -> None:
    raw = payload.refresh_token
    user_id = parse_refresh_token_user_id(raw)
    if user_id is None:
        return
    await apply_db_context(session, user_id=user_id)
    token = await repo.get_refresh_token_by_hash(session, hash_refresh_token(raw))
    if token is None or token.user_id != user_id:
        return
    now = datetime.now(timezone.utc)
    await session.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == token.family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )


async def get_me(session: AsyncSession, user_id: uuid.UUID, tenant_id: uuid.UUID | None, permissions: list[str]) -> MeResponse:
    user = await repo.get_user_by_id(session, user_id)
    if user is None or user.deleted_at is not None:
        raise api_error(401, "invalid_token", "User account is not active.")
    membership_rows = await _membership_rows(session, user.id)
    return MeResponse(
        user=UserMe.model_validate(user),
        memberships=_summaries(membership_rows),
        active_company_id=tenant_id,
        permissions=permissions,
    )


__all__ = [
    "TokenError",
    "compute_permissions",
    "get_me",
    "login",
    "logout",
    "refresh",
]
