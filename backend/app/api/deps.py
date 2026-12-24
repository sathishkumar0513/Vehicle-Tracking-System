"""Authentication and permission dependencies."""

from __future__ import annotations

import uuid

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import api_error
from app.core.request_meta import RequestMeta, get_request_meta
from app.integrations.traccar.traccar_client import TraccarClient, get_shared_client
from app.services.principal_service import Principal, PrincipalAuthError, resolve_principal

bearer_scheme = HTTPBearer(auto_error=False)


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
    try:
        return await resolve_principal(session, credentials.credentials)
    except PrincipalAuthError as exc:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        raise api_error(exc.status_code, exc.code, exc.message, headers=headers) from None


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
