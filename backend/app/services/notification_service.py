"""Notification records and delivery logs for new alerts.

Each new alert gets one pending notification per configured channel
(`ALERT_NOTIFICATION_CHANNELS`, default `in_app`). The notification worker
(`app.workers.notification_worker`) dispatches pending notifications and writes
one delivery log per attempt. Only `in_app` has a delivery handler in Phase 1.
Other channels fail honestly with `provider = unconfigured`; they are never
marked as delivered.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.db import apply_db_context, get_session_factory
from app.models.alerts import Alert, Notification, NotificationDeliveryLog

logger = logging.getLogger(__name__)

NOTIFICATION_CHANNELS = ("in_app", "email", "sms", "whatsapp")
IN_APP_PROVIDER = "in_app"
UNCONFIGURED_PROVIDER = "unconfigured"
UNCONFIGURED_ERROR = "No delivery provider is configured for this channel."
MAX_NOTIFICATIONS_PER_TENANT = 100


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def configured_channels() -> tuple[str, ...]:
    """Return the valid, de-duplicated channels from settings."""
    raw = get_settings().alert_notification_channels
    channels: list[str] = []
    for item in raw.split(","):
        value = item.strip().lower()
        if value in NOTIFICATION_CHANNELS and value not in channels:
            channels.append(value)
    return tuple(channels) or ("in_app",)


def add_alert_notifications(
    session: AsyncSession,
    alerts: list[Alert],
    *,
    channels: tuple[str, ...] | None = None,
) -> int:
    """Add one pending notification per alert and channel. Flush alerts first."""
    selected = channels if channels is not None else configured_channels()
    rows = [
        Notification(
            tenant_id=alert.tenant_id,
            alert_id=alert.id,
            channel=channel,
            status="pending",
        )
        for alert in alerts
        if alert.id is not None
        for channel in selected
    ]
    if rows:
        session.add_all(rows)
    return len(rows)


def _dispatch_one(
    session: AsyncSession, notification: Notification, dispatched_at: datetime
) -> None:
    notification.attempts += 1
    notification.updated_at = dispatched_at
    if notification.channel == "in_app":
        provider, error = IN_APP_PROVIDER, None
    else:
        provider, error = UNCONFIGURED_PROVIDER, UNCONFIGURED_ERROR
    succeeded = error is None
    notification.status = "sent" if succeeded else "failed"
    notification.sent_at = dispatched_at if succeeded else None
    notification.last_error = error
    session.add(
        NotificationDeliveryLog(
            tenant_id=notification.tenant_id,
            notification_id=notification.id,
            channel=notification.channel,
            provider=provider,
            attempt=notification.attempts,
            status="succeeded" if succeeded else "failed",
            provider_message_id=None,
            error=error,
            attempted_at=dispatched_at,
        )
    )


async def dispatch_pending_notifications(*, now: datetime | None = None) -> int:
    """Dispatch pending notifications per active company. Returns attempts made."""
    dispatch_time = _utc(now) if now is not None else datetime.now(timezone.utc)
    async with get_session_factory()() as lookup:
        result = await lookup.scalars(
            text("SELECT tenant_id FROM app_list_pending_notification_tenants()")
        )
        tenant_ids = list(result.all())

    total = 0
    for tenant_id in tenant_ids:
        async with get_session_factory()() as session:
            try:
                locked = await session.scalar(
                    text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"),
                    {"key": f"notification-dispatch:{tenant_id}"},
                )
                if not locked:
                    await session.rollback()
                    continue
                await apply_db_context(session, tenant_id=tenant_id)
                rows = list(
                    await session.scalars(
                        select(Notification)
                        .where(
                            Notification.tenant_id == tenant_id,
                            Notification.status == "pending",
                        )
                        .order_by(Notification.created_at.asc(), Notification.id.asc())
                        .limit(MAX_NOTIFICATIONS_PER_TENANT)
                        .with_for_update(skip_locked=True)
                    )
                )
                for notification in rows:
                    _dispatch_one(session, notification, dispatch_time)
                await session.commit()
                total += len(rows)
            except Exception:
                await session.rollback()
                logger.exception(
                    "Notification dispatch failed for tenant %s", tenant_id
                )
    return total
