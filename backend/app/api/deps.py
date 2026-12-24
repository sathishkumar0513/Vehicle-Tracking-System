"""Authentication and permission dependencies."""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import apply_db_context, get_db
from app.core.errors import api_error
from app.core.request_meta import RequestMeta, get_request_meta
from app.core.security import TokenError, decode_access_token
from app.integrations.traccar.traccar_client import TraccarClient, get_shared_client
from app.repositories import identity as repo

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    email: str
    full_name: str
    tenant_id: uuid.UUID | None
    membership_id: uuid.UUID | None
    role: str | None
    is_platform_admin: bool
    permissions: frozenset[str]


def get_meta(meta: RequestMeta = Depends(get_request_meta)) -> RequestMeta:
    return meta


async def get_traccar_client_dep() -> TraccarClient | None:
    """Server-side Traccar client when TRACCAR_ENABLED is true, else None."""
    if not get_settings().traccar_enabled:
        return None
    return get_shared_client()


async def get_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    session: AsyncSession = Depends(get_db),
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise api_error(
            401,
            "missing_token",
            "Authentication is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    settings = get_settings()
    try:
        payload = decode_access_token(settings, credentials.credentials)
    except TokenError:
        raise api_error(
            401,
            "invalid_token",
            "Access token is invalid or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from None

    user_id = uuid.UUID(str(payload["sub"]))
    tenant_id = uuid.UUID(payload["tid"]) if payload.get("tid") else None
    membership_id = uuid.UUID(payload["mid"]) if payload.get("mid") else None

    # First pass: user context only. The platform-admin flag comes from the
    # database row, never from the token claim alone.
    await apply_db_context(session, tenant_id=tenant_id, user_id=user_id, is_platform_admin=False)
    user = await repo.get_user_by_id(session, user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        raise api_error(401, "invalid_token", "User account is not active.")

    await apply_db_context(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        is_platform_admin=user.is_platform_admin,
    )

    role_code: str | None = None
    permissions: set[str] = set()

    if tenant_id is not None:
        company = await repo.get_company_by_id(session, tenant_id)
        if company is None or company.deleted_at is not None:
            raise api_error(401, "invalid_token", "Active company not found.")
        if company.status != "active":
            raise api_error(403, "company_inactive", "This company is not active.")
        membership = await repo.get_membership_for_context(
            session, membership_id=membership_id, user_id=user_id, tenant_id=tenant_id
        )
        if membership is None:
            raise api_error(
                403, "membership_inactive", "Your membership in this company is not active."
            )
        role = await repo.get_role_by_id(session, membership.role_id)
        if role is None:
            raise api_error(403, "forbidden", "Your role is not configured.")
        role_code = role.code
        permissions.update(await repo.list_permission_codes_for_role(session, role_code))
    elif not user.is_platform_admin:
        raise api_error(403, "no_active_company", "No active company is selected. Sign in again.")

    if user.is_platform_admin:
        permissions.update(await repo.list_permission_codes_for_role(session, "super_admin"))

    return Principal(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        tenant_id=tenant_id,
        membership_id=membership_id,
        role=role_code,
        is_platform_admin=user.is_platform_admin,
        permissions=frozenset(permissions),
    )


def require_permission(code: str):
    async def dependency(principal: Principal = Depends(get_principal)) -> Principal:
        if code not in principal.permissions:
            raise api_error(403, "forbidden", "You do not have permission to perform this action.")
        return principal

    return dependency


def ensure_tenant(principal: Principal) -> uuid.UUID:
    if principal.tenant_id is None:
        raise api_error(403, "no_active_company", "No active company is selected.")
    return principal.tenant_id
