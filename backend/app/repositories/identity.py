"""Data access helpers for identity, tenancy, roles and tokens.

All functions take an AsyncSession that already carries the RLS context set by
the API dependency or the auth service. Callers must not build raw SQL from
user input.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.identity import (
    Company,
    CompanySetting,
    Membership,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    User,
)


async def get_user_by_email(session: AsyncSession, email: str) -> User | None:
    return await session.scalar(
        select(User).where(func.lower(User.email) == email.lower(), User.deleted_at.is_(None))
    )


async def get_user_by_id(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await session.get(User, user_id)


async def get_company_by_id(session: AsyncSession, company_id: uuid.UUID) -> Company | None:
    return await session.scalar(select(Company).where(Company.id == company_id))


async def get_company_by_code(session: AsyncSession, code: str) -> Company | None:
    return await session.scalar(select(Company).where(Company.code == code))


async def list_companies(session: AsyncSession) -> list[Company]:
    result = await session.scalars(select(Company).where(Company.deleted_at.is_(None)).order_by(Company.name))
    return list(result)


async def get_company_settings(session: AsyncSession, tenant_id: uuid.UUID) -> CompanySetting | None:
    return await session.scalar(select(CompanySetting).where(CompanySetting.tenant_id == tenant_id))


async def get_role_by_code(session: AsyncSession, code: str) -> Role | None:
    return await session.scalar(select(Role).where(Role.code == code))


async def get_role_by_id(session: AsyncSession, role_id: uuid.UUID) -> Role | None:
    return await session.get(Role, role_id)


async def list_roles(session: AsyncSession) -> list[Role]:
    result = await session.scalars(select(Role).order_by(Role.code))
    return list(result)


async def list_permission_codes_for_role(session: AsyncSession, role_code: str) -> list[str]:
    result = await session.scalars(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Role, Role.id == RolePermission.role_id)
        .where(Role.code == role_code)
        .order_by(Permission.code)
    )
    return list(result)


async def get_user_memberships(
    session: AsyncSession, user_id: uuid.UUID
) -> list[tuple[Membership, Company, Role]]:
    result = await session.execute(
        select(Membership, Company, Role)
        .join(Company, Company.id == Membership.tenant_id)
        .join(Role, Role.id == Membership.role_id)
        .where(Membership.user_id == user_id, Membership.deleted_at.is_(None))
        .order_by(Membership.created_at)
    )
    return [(row[0], row[1], row[2]) for row in result.all()]


async def get_membership_for_context(
    session: AsyncSession,
    *,
    membership_id: uuid.UUID | None,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
) -> Membership | None:
    query = select(Membership).where(
        Membership.user_id == user_id,
        Membership.tenant_id == tenant_id,
        Membership.status == "active",
        Membership.deleted_at.is_(None),
    )
    if membership_id is not None:
        query = query.where(Membership.id == membership_id)
    return await session.scalar(query)


async def get_tenant_memberships(
    session: AsyncSession, tenant_id: uuid.UUID, *, include_removed: bool = False
) -> list[tuple[Membership, User, Role]]:
    query = (
        select(Membership, User, Role)
        .join(User, User.id == Membership.user_id)
        .join(Role, Role.id == Membership.role_id)
        .where(Membership.tenant_id == tenant_id)
        .order_by(Membership.created_at)
    )
    if not include_removed:
        query = query.where(Membership.deleted_at.is_(None))
    result = await session.execute(query)
    return [(row[0], row[1], row[2]) for row in result.all()]


async def get_tenant_membership(
    session: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID, *, include_removed: bool = False
) -> tuple[Membership, User, Role] | None:
    query = (
        select(Membership, User, Role)
        .join(User, User.id == Membership.user_id)
        .join(Role, Role.id == Membership.role_id)
        .where(Membership.tenant_id == tenant_id, Membership.user_id == user_id)
    )
    if not include_removed:
        query = query.where(Membership.deleted_at.is_(None))
    row = (await session.execute(query)).first()
    if row is None:
        return None
    return row[0], row[1], row[2]


async def count_active_company_admins(
    session: AsyncSession, *, tenant_id: uuid.UUID, exclude_user_id: uuid.UUID | None = None
) -> int:
    query = (
        select(func.count())
        .select_from(Membership)
        .join(Role, Role.id == Membership.role_id)
        .where(
            Membership.tenant_id == tenant_id,
            Membership.status == "active",
            Membership.deleted_at.is_(None),
            Role.code == "company_admin",
        )
    )
    if exclude_user_id is not None:
        query = query.where(Membership.user_id != exclude_user_id)
    return int(await session.scalar(query) or 0)


async def get_refresh_token_by_hash(session: AsyncSession, token_hash: str) -> RefreshToken | None:
    return await session.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
