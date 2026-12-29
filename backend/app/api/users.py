"""Company user and membership routes."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    Principal,
    ensure_tenant,
    get_meta,
    require_permission,
)
from app.core.db import get_db
from app.core.request_meta import RequestMeta
from app.schemas.user import CompanyUserRead, UserInviteRequest, UserUpdateRequest
from app.services import user_service

router = APIRouter(prefix="/users", tags=["users"])


@router.get("", response_model=list[CompanyUserRead])
async def list_users(
    principal: Principal = Depends(require_permission("users.read")),
    session: AsyncSession = Depends(get_db),
) -> list[CompanyUserRead]:
    tenant_id = ensure_tenant(principal)
    return await user_service.list_company_users(session, tenant_id=tenant_id)


@router.post("/invite", response_model=CompanyUserRead, status_code=status.HTTP_201_CREATED)
async def invite_user(
    payload: UserInviteRequest,
    principal: Principal = Depends(require_permission("users.invite")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> CompanyUserRead:
    tenant_id = ensure_tenant(principal)
    return await user_service.invite_user(
        session,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        actor_is_platform_admin=principal.is_platform_admin,
        meta=meta,
    )


@router.patch("/{user_id}", response_model=CompanyUserRead)
async def update_user(
    user_id: uuid.UUID,
    payload: UserUpdateRequest,
    principal: Principal = Depends(require_permission("users.update")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> CompanyUserRead:
    tenant_id = ensure_tenant(principal)
    return await user_service.update_user(
        session,
        user_id,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_user(
    user_id: uuid.UUID,
    principal: Principal = Depends(require_permission("users.remove")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> Response:
    tenant_id = ensure_tenant(principal)
    await user_service.remove_user(
        session,
        user_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
