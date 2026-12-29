"""Company onboarding, profile, status and settings services."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import apply_db_context
from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.core.security import hash_password
from app.models.identity import Company, CompanySetting, Membership, User
from app.repositories import audit as audit_repo
from app.repositories import identity as repo
from app.schemas.company import (
    CompanyCreate,
    CompanySettingsUpdate,
    CompanyUpdate,
)


def _slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    slug = slug[:40].strip("-")
    return slug if len(slug) >= 2 else "company"


def _company_snapshot(company: Company) -> dict[str, object]:
    return {
        "name": company.name,
        "code": company.code,
        "email": company.email,
        "phone": company.phone,
        "address": company.address,
        "status": company.status,
        "timezone": company.timezone,
    }


def _settings_snapshot(settings: CompanySetting) -> dict[str, object]:
    return {
        "timezone": settings.timezone,
        "distance_unit": settings.distance_unit,
        "speed_unit": settings.speed_unit,
        "currency": settings.currency,
        "offline_threshold_minutes": settings.offline_threshold_minutes,
        "overspeed_threshold_kmh": (
            float(settings.overspeed_threshold_kmh)
            if settings.overspeed_threshold_kmh is not None
            else None
        ),
        "stoppage_threshold_minutes": settings.stoppage_threshold_minutes,
    }


async def _unique_company_code(session: AsyncSession, requested: str | None, name: str) -> str:
    if requested:
        if await repo.get_company_by_code(session, requested) is not None:
            raise api_error(409, "company_code_taken", "Company code is already in use.")
        return requested
    base = _slugify(name)
    candidate = base
    suffix = 2
    while await repo.get_company_by_code(session, candidate) is not None:
        candidate = f"{base[:44]}-{suffix}"
        suffix += 1
    return candidate


async def create_company(
    session: AsyncSession, payload: CompanyCreate, actor_user_id: uuid.UUID, meta: RequestMeta
) -> Company:
    """Platform-admin only (permission checked by the route)."""
    code = await _unique_company_code(session, payload.code, payload.name)
    now = datetime.now(timezone.utc)

    company = Company(
        name=payload.name.strip(),
        code=code,
        email=str(payload.email).strip().lower() if payload.email else None,
        phone=payload.phone,
        address=payload.address,
        timezone=payload.timezone,
        status="active",
    )
    session.add(company)
    await session.flush()

    session.add(CompanySetting(tenant_id=company.id, timezone=payload.timezone))

    admin_email: str | None = None
    if payload.admin is not None:
        admin_email = str(payload.admin.email).strip().lower()
        # Platform admin context + login_email lets us find an existing user
        # by email without exposing other tenants' users to company admins.
        await apply_db_context(
            session,
            user_id=actor_user_id,
            is_platform_admin=True,
            login_email=admin_email,
        )
        user = await repo.get_user_by_email(session, admin_email)
        if user is None:
            user = User(
                email=admin_email,
                password_hash=hash_password(payload.admin.password),
                full_name=payload.admin.full_name.strip(),
                phone=payload.admin.phone,
                is_active=True,
            )
            session.add(user)
            await session.flush()
        elif not user.is_active or user.deleted_at is not None:
            raise api_error(409, "user_inactive", "The admin email belongs to an inactive user.")

        role = await repo.get_role_by_code(session, "company_admin")
        if role is None:
            raise api_error(500, "seed_missing", "Company Admin role is not configured.")
        session.add(
            Membership(
                tenant_id=company.id,
                user_id=user.id,
                role_id=role.id,
                status="active",
                invited_by=actor_user_id,
                joined_at=now,
            )
        )
        await apply_db_context(session, user_id=actor_user_id, is_platform_admin=True)

    after: dict[str, object] = _company_snapshot(company)
    if admin_email:
        after["admin_email"] = admin_email
    await audit_repo.add_audit_log(
        session,
        tenant_id=company.id,
        actor_user_id=actor_user_id,
        action="company.create",
        resource_type="company",
        resource_id=str(company.id),
        after=after,
        meta=meta,
    )
    await session.flush()
    return company


async def list_companies(session: AsyncSession) -> list[Company]:
    """RLS limits the result: platform admins see all, others see their own companies."""
    return await repo.list_companies(session)


async def get_company(session: AsyncSession, company_id: uuid.UUID) -> Company:
    company = await repo.get_company_by_id(session, company_id)
    if company is None or company.deleted_at is not None:
        raise api_error(404, "not_found", "Company not found.")
    return company


async def update_company(
    session: AsyncSession,
    company_id: uuid.UUID,
    payload: CompanyUpdate,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> Company:
    company = await get_company(session, company_id)
    before = _company_snapshot(company)
    changes = payload.model_dump(exclude_unset=True)
    if "email" in changes and changes["email"] is not None:
        changes["email"] = str(changes["email"]).strip().lower()
    for field, value in changes.items():
        if field == "name" and value is not None:
            value = value.strip()
        setattr(company, field, value)
    await session.flush()
    await session.refresh(company)
    await audit_repo.add_audit_log(
        session,
        tenant_id=company.id,
        actor_user_id=actor_user_id,
        action="company.update",
        resource_type="company",
        resource_id=str(company.id),
        before=before,
        after=_company_snapshot(company),
        meta=meta,
    )
    return company


async def set_company_status(
    session: AsyncSession,
    company_id: uuid.UUID,
    status: str,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> Company:
    company = await get_company(session, company_id)
    before = {"status": company.status}
    company.status = status
    await session.flush()
    await session.refresh(company)
    await audit_repo.add_audit_log(
        session,
        tenant_id=company.id,
        actor_user_id=actor_user_id,
        action=f"company.{status}",
        resource_type="company",
        resource_id=str(company.id),
        before=before,
        after={"status": status},
        meta=meta,
    )
    return company


async def get_or_create_settings(session: AsyncSession, tenant_id: uuid.UUID) -> CompanySetting:
    settings = await repo.get_company_settings(session, tenant_id=tenant_id)
    if settings is None:
        settings = CompanySetting(tenant_id=tenant_id)
        session.add(settings)
        await session.flush()
    return settings


async def update_settings(
    session: AsyncSession,
    tenant_id: uuid.UUID,
    payload: CompanySettingsUpdate,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> CompanySetting:
    settings = await get_or_create_settings(session, tenant_id=tenant_id)
    before = _settings_snapshot(settings)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(settings, field, value)
    await session.flush()
    await session.refresh(settings)
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="company_settings.update",
        resource_type="company_settings",
        resource_id=str(settings.id),
        before=before,
        after=_settings_snapshot(settings),
        meta=meta,
    )
    return settings
