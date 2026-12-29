"""Authentication routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, get_meta, get_principal
from app.core.config import get_settings
from app.core.db import get_db
from app.core.errors import api_error
from app.core.rate_limit import login_limiter
from app.core.request_meta import RequestMeta
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    LogoutRequest,
    MeResponse,
    RefreshRequest,
)
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=AuthResponse)
async def login(
    payload: LoginRequest,
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> AuthResponse:
    settings = get_settings()
    if not login_limiter.allow(
        f"login:{meta.ip_address or 'unknown'}", settings.login_rate_limit_per_minute
    ):
        raise api_error(429, "rate_limited", "Too many login requests. Try again later.")
    return await auth_service.login(session, payload, meta)


@router.post("/refresh", response_model=AuthResponse)
async def refresh(
    payload: RefreshRequest,
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> AuthResponse:
    settings = get_settings()
    if not login_limiter.allow(
        f"refresh:{meta.ip_address or 'unknown'}", settings.login_rate_limit_per_minute
    ):
        raise api_error(429, "rate_limited", "Too many refresh requests. Try again later.")
    return await auth_service.refresh(session, payload, meta)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    payload: LogoutRequest,
    session: AsyncSession = Depends(get_db),
) -> Response:
    await auth_service.logout(session, payload)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/me", response_model=MeResponse)
async def me(
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_db),
) -> MeResponse:
    return await auth_service.get_me(
        session,
        user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        permissions=sorted(principal.permissions),
    )
