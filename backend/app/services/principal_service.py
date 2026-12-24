"""Resolve an access token to an authenticated principal.

Shared by the HTTP dependency layer and the tracking WebSocket gateway so both
apply the same token, membership, company-status and permission checks.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import apply_db_context
from app.core.security import TokenError, decode_access_token
from app.repositories import identity as repo


class PrincipalAuthError(Exception):
    """Authentication or authorization failure for a principal."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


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
    token_expires_at: datetime | None = None


async def resolve_principal(
    session: AsyncSession,
    token: str,
    *,
    company_id: uuid.UUID | None = None,
) -> Principal:
    settings = get_settings()
    try:
        payload = decode_access_token(settings, token)
    except TokenError:
        raise PrincipalAuthError(
            401, "invalid_token", "Access token is invalid or expired."
        ) from None

    user_id = uuid.UUID(str(payload["sub"]))
    tenant_id = uuid.UUID(payload["tid"]) if payload.get("tid") else None
    membership_id = uuid.UUID(payload["mid"]) if payload.get("mid") else None
    if company_id is not None and company_id != tenant_id:
        raise PrincipalAuthError(
            403,
            "company_mismatch",
            "The selected company does not match this access token.",
        )
    token_expires_at = datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc)

    # First pass: user context only. The platform-admin flag comes from the
    # database row, never from the token claim alone.
    await apply_db_context(session, tenant_id=tenant_id, user_id=user_id, is_platform_admin=False)
    user = await repo.get_user_by_id(session, user_id)
    if user is None or not user.is_active or user.deleted_at is not None:
        raise PrincipalAuthError(401, "invalid_token", "User account is not active.")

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
            raise PrincipalAuthError(401, "invalid_token", "Active company not found.")
        if company.status != "active":
            raise PrincipalAuthError(403, "company_inactive", "This company is not active.")
        membership = await repo.get_membership_for_context(
            session, membership_id=membership_id, user_id=user_id, tenant_id=tenant_id
        )
        if membership is None:
            raise PrincipalAuthError(
                403, "membership_inactive", "Your membership in this company is not active."
            )
        role = await repo.get_role_by_id(session, membership.role_id)
        if role is None:
            raise PrincipalAuthError(403, "forbidden", "Your role is not configured.")
        role_code = role.code
        permissions.update(await repo.list_permission_codes_for_role(session, role_code))
    elif not user.is_platform_admin:
        raise PrincipalAuthError(
            403, "no_active_company", "No active company is selected. Sign in again."
        )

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
        token_expires_at=token_expires_at,
    )
