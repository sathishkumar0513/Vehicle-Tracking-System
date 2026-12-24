"""Audit, login history and security event writers.

login_history, security_events and audit_logs are append-only (RLS allows
INSERT and scoped SELECT only). Writes use Core INSERT without RETURNING so
an unauthenticated login attempt can be recorded even though the new row is
not visible to the current RLS context yet.

The *_independent helpers open their own short session so failed-login
records persist even when the request fails.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session_factory
from app.core.request_meta import RequestMeta
from app.models.audit import AuditLog, LoginHistory, SecurityEvent


def _login_values(
    *,
    tenant_id: uuid.UUID | None,
    user_id: uuid.UUID | None,
    email_attempted: str,
    result: str,
    failure_reason: str | None,
    meta: RequestMeta,
) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "tenant_id": tenant_id,
        "user_id": user_id,
        "email_attempted": email_attempted.lower()[:255],
        "result": result,
        "failure_reason": failure_reason,
        "ip_address": meta.ip_address,
        "user_agent": meta.user_agent,
        "created_at": datetime.now(timezone.utc),
    }


def _security_values(
    *,
    event_type: str,
    severity: str,
    tenant_id: uuid.UUID | None,
    user_id: uuid.UUID | None,
    details: dict[str, Any] | None,
    meta: RequestMeta,
) -> dict[str, Any]:
    return {
        "id": uuid.uuid4(),
        "tenant_id": tenant_id,
        "user_id": user_id,
        "event_type": event_type,
        "severity": severity,
        "details": details or {},
        "ip_address": meta.ip_address,
        "created_at": datetime.now(timezone.utc),
    }


async def add_login_history(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    email_attempted: str,
    result: str,
    failure_reason: str | None = None,
    meta: RequestMeta,
) -> None:
    await session.execute(
        insert(LoginHistory).values(
            **_login_values(
                tenant_id=tenant_id,
                user_id=user_id,
                email_attempted=email_attempted,
                result=result,
                failure_reason=failure_reason,
                meta=meta,
            )
        )
    )


async def add_login_history_independent(
    *,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    email_attempted: str,
    result: str,
    failure_reason: str | None = None,
    meta: RequestMeta,
) -> None:
    async with get_session_factory()() as session:
        await session.execute(
            insert(LoginHistory).values(
                **_login_values(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    email_attempted=email_attempted,
                    result=result,
                    failure_reason=failure_reason,
                    meta=meta,
                )
            )
        )
        await session.commit()


async def add_security_event(
    session: AsyncSession,
    *,
    event_type: str,
    severity: str = "medium",
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
    meta: RequestMeta,
) -> None:
    await session.execute(
        insert(SecurityEvent).values(
            **_security_values(
                event_type=event_type,
                severity=severity,
                tenant_id=tenant_id,
                user_id=user_id,
                details=details,
                meta=meta,
            )
        )
    )


async def add_security_event_independent(
    *,
    event_type: str,
    severity: str = "medium",
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
    meta: RequestMeta,
) -> None:
    async with get_session_factory()() as session:
        await session.execute(
            insert(SecurityEvent).values(
                **_security_values(
                    event_type=event_type,
                    severity=severity,
                    tenant_id=tenant_id,
                    user_id=user_id,
                    details=details,
                    meta=meta,
                )
            )
        )
        await session.commit()


async def add_audit_log(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    meta: RequestMeta,
) -> None:
    await session.execute(
        insert(AuditLog).values(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            before=before,
            after=after,
            ip_address=meta.ip_address,
            user_agent=meta.user_agent,
            request_id=meta.request_id,
            created_at=datetime.now(timezone.utc),
        )
    )
