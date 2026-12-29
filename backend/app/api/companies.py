"""Company routes (platform admin and company settings)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import (
    Principal,
    ensure_tenant,
    get_meta,
    get_principal,
    require_permission,
)
from app.core.db import get_db
from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.schemas.company import (
    CompanyCreate,
    CompanyRead,
    CompanySettingsRead,
    CompanySettingsUpdate,
    CompanyUpdate,
)
from app.services import company_service

router = APIRouter(tags=["companies"])


@router.get("/companies", response_model=list[CompanyRead])
async def list_companies(
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_db),
) -> list[CompanyRead]:
    # RLS limits rows: platform admins see all; other users see companies
    # where they hold an active membership.
    return await company_service.list_companies(session)  # type: ignore[return-value]


@router.post("/companies", response_model=CompanyRead, status_code=status.HTTP_201_CREATED)
async def create_company(
    payload: CompanyCreate,
    principal: Principal = Depends(require_permission("platform.companies.create")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> CompanyRead:
    return await company_service.create_company(session, payload, principal.user_id, meta)  # type: ignore[return-value]


@router.get("/companies/{company_id}", response_model=CompanyRead)
async def get_company(
    company_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_db),
) -> CompanyRead:
    return await company_service.get_company(session, company_id)  # type: ignore[return-value]


@router.patch("/companies/{company_id}", response_model=CompanyRead)
async def update_company(
    company_id: uuid.UUID,
    payload: CompanyUpdate,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> CompanyRead:
    if "platform.companies.manage" not in principal.permissions:
        if principal.tenant_id != company_id:
            # Hide other companies from non-platform users.
            raise api_error(404, "not_found", "Company not found.")
        if "company.manage" not in principal.permissions:
            raise api_error(403, "forbidden", "You do not have permission to perform this action.")
    return await company_service.update_company(  # type: ignore[return-value]
        session, company_id, payload, principal.user_id, meta
    )


@router.post("/companies/{company_id}/activate", response_model=CompanyRead)
async def activate_company(
    company_id: uuid.UUID,
    principal: Principal = Depends(require_permission("platform.companies.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> CompanyRead:
    return await company_service.set_company_status(  # type: ignore[return-value]
        session, company_id, "active", principal.user_id, meta
    )


@router.post("/companies/{company_id}/deactivate", response_model=CompanyRead)
async def deactivate_company(
    company_id: uuid.UUID,
    principal: Principal = Depends(require_permission("platform.companies.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> CompanyRead:
    return await company_service.set_company_status(  # type: ignore[return-value]
        session, company_id, "inactive", principal.user_id, meta
    )


@router.get("/company/settings", response_model=CompanySettingsRead)
async def get_company_settings(
    principal: Principal = Depends(require_permission("company.read")),
    session: AsyncSession = Depends(get_db),
) -> CompanySettingsRead:
    tenant_id = ensure_tenant(principal)
    return await company_service.get_or_create_settings(session, tenant_id=tenant_id)  # type: ignore[return-value]


@router.patch("/company/settings", response_model=CompanySettingsRead)
async def update_company_settings(
    payload: CompanySettingsUpdate,
    principal: Principal = Depends(require_permission("company.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> CompanySettingsRead:
    tenant_id = ensure_tenant(principal)
    return await company_service.update_settings(  # type: ignore[return-value]
        session, tenant_id=tenant_id, payload=payload, actor_user_id=principal.user_id, meta=meta
    )
