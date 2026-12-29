"""Alert routes: alert rules, alert list, detail, acknowledge and resolve."""

from __future__ import annotations

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, ensure_tenant, get_meta, require_permission
from app.core.db import get_db
from app.core.request_meta import RequestMeta
from app.schemas.alert import (
    AlertRead,
    AlertRuleCreate,
    AlertRuleRead,
    AlertRuleUpdate,
    NotificationRead,
)
from app.schemas.common import Page
from app.services import alert_service

router = APIRouter(prefix="/alerts", tags=["alerts"])


# ---------- Alert rules (declared before /{alert_id} so "rules" is not parsed as an ID) ----------


@router.get("/rules", response_model=Page[AlertRuleRead])
async def list_alert_rules(
    alert_type: str | None = Query(default=None, alias="type", max_length=30),
    is_active: bool | None = Query(default=None),
    vehicle_id: uuid.UUID | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: Principal = Depends(require_permission("alerts.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[AlertRuleRead]:
    tenant_id = ensure_tenant(principal)
    return await alert_service.list_rules(
        session,
        tenant_id=tenant_id,
        alert_type=alert_type,
        is_active=is_active,
        vehicle_id=vehicle_id,
        page=page,
        page_size=page_size,
    )


@router.post("/rules", response_model=AlertRuleRead, status_code=status.HTTP_201_CREATED)
async def create_alert_rule(
    payload: AlertRuleCreate,
    principal: Principal = Depends(require_permission("alerts.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> AlertRuleRead:
    tenant_id = ensure_tenant(principal)
    result = await alert_service.create_rule(
        session,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
    await session.commit()
    return result


@router.get("/rules/{rule_id}", response_model=AlertRuleRead)
async def get_alert_rule(
    rule_id: uuid.UUID,
    principal: Principal = Depends(require_permission("alerts.read")),
    session: AsyncSession = Depends(get_db),
) -> AlertRuleRead:
    tenant_id = ensure_tenant(principal)
    return await alert_service.get_rule(session, tenant_id=tenant_id, rule_id=rule_id)


@router.patch("/rules/{rule_id}", response_model=AlertRuleRead)
async def update_alert_rule(
    rule_id: uuid.UUID,
    payload: AlertRuleUpdate,
    principal: Principal = Depends(require_permission("alerts.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> AlertRuleRead:
    tenant_id = ensure_tenant(principal)
    result = await alert_service.update_rule(
        session,
        rule_id,
        payload,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
    await session.commit()
    return result


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_alert_rule(
    rule_id: uuid.UUID,
    principal: Principal = Depends(require_permission("alerts.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> Response:
    tenant_id = ensure_tenant(principal)
    await alert_service.delete_rule(
        session,
        rule_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------- Alerts ----------


@router.get("", response_model=Page[AlertRead])
async def list_alerts(
    status_filter: str | None = Query(default=None, alias="status", max_length=20),
    alert_type: str | None = Query(default=None, alias="type", max_length=30),
    vehicle_id: uuid.UUID | None = Query(default=None),
    from_time: datetime | None = Query(default=None, alias="from"),
    to_time: datetime | None = Query(default=None, alias="to"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    principal: Principal = Depends(require_permission("alerts.read")),
    session: AsyncSession = Depends(get_db),
) -> Page[AlertRead]:
    tenant_id = ensure_tenant(principal)
    return await alert_service.list_alerts(
        session,
        tenant_id=tenant_id,
        status=status_filter,
        alert_type=alert_type,
        vehicle_id=vehicle_id,
        from_time=from_time,
        to_time=to_time,
        page=page,
        page_size=page_size,
    )


@router.get("/{alert_id}", response_model=AlertRead)
async def get_alert(
    alert_id: uuid.UUID,
    principal: Principal = Depends(require_permission("alerts.read")),
    session: AsyncSession = Depends(get_db),
) -> AlertRead:
    tenant_id = ensure_tenant(principal)
    return await alert_service.get_alert(session, tenant_id=tenant_id, alert_id=alert_id)


@router.get("/{alert_id}/notifications", response_model=list[NotificationRead])
async def list_alert_notifications(
    alert_id: uuid.UUID,
    principal: Principal = Depends(require_permission("alerts.read")),
    session: AsyncSession = Depends(get_db),
) -> list[NotificationRead]:
    tenant_id = ensure_tenant(principal)
    return await alert_service.list_alert_notifications(
        session, tenant_id=tenant_id, alert_id=alert_id
    )


@router.post("/{alert_id}/acknowledge", response_model=AlertRead)
async def acknowledge_alert(
    alert_id: uuid.UUID,
    principal: Principal = Depends(require_permission("alerts.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> AlertRead:
    tenant_id = ensure_tenant(principal)
    return await alert_service.acknowledge_alert(
        session,
        alert_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )


@router.post("/{alert_id}/resolve", response_model=AlertRead)
async def resolve_alert(
    alert_id: uuid.UUID,
    principal: Principal = Depends(require_permission("alerts.manage")),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_meta),
) -> AlertRead:
    tenant_id = ensure_tenant(principal)
    return await alert_service.resolve_alert(
        session,
        alert_id,
        tenant_id=tenant_id,
        actor_user_id=principal.user_id,
        meta=meta,
    )
