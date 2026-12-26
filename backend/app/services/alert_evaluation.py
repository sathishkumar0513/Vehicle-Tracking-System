"""Automatic alert evaluation for overspeed and offline rules.

Overspeed rules run inside the position ingestion transaction for each newer
fix of an assigned device. Offline rules run in a periodic worker
(`app.workers.alert_worker`): it lists tenants with active offline rules
through a SECURITY DEFINER function, then evaluates each tenant in its own
transaction with the tenant RLS context. When an offline rule threshold is
reached, the worker also marks the device's `current_positions.status` as
`offline`; the next ingested fix restores the derived movement status.

Cooldown is per rule and vehicle: a new alert is suppressed when an alert for
the same rule and vehicle already exists with `occurred_at` at or after
`candidate occurred_at - cooldown_seconds`. So `cooldown_seconds = 0` still
creates one alert per overspeed fix and one alert per offline episode.
"""

from __future__ import annotations

import logging
import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import apply_db_context, get_session_factory
from app.models.alerts import Alert, AlertRule
from app.repositories import alerts as repo
from app.repositories import tracking as tracking_repo
from app.repositories import trips as trips_repo

logger = logging.getLogger(__name__)


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso(moment: datetime) -> str:
    return _utc(moment).isoformat().replace("+00:00", "Z")


def _threshold(rule: AlertRule, key: str) -> tuple[float, int | float] | None:
    """Return (limit as float, stored number) or None for a malformed rule."""
    raw: Any = (rule.threshold or {}).get(key)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    try:
        number = float(raw)
    except OverflowError:
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return number, raw


def _new_alert(
    *,
    tenant_id: uuid.UUID,
    rule: AlertRule,
    vehicle_id: uuid.UUID,
    device_id: uuid.UUID,
    trip_id: uuid.UUID | None,
    position_id: uuid.UUID | None,
    occurred_at: datetime,
    message: str,
    details: dict[str, Any],
) -> Alert:
    return Alert(
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        device_id=device_id,
        trip_id=trip_id,
        rule_id=rule.id,
        alert_type=rule.alert_type,
        severity=rule.severity,
        status="open",
        occurred_at=occurred_at,
        position_id=position_id,
        message=message,
        details=details,
    )


async def _in_cooldown(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    rule: AlertRule,
    vehicle_id: uuid.UUID,
    occurred_at: datetime,
) -> bool:
    """True when this rule and vehicle already alerted inside the cooldown window."""
    since = occurred_at - timedelta(seconds=rule.cooldown_seconds)
    return await repo.has_alert_since(
        session,
        tenant_id=tenant_id,
        rule_id=rule.id,
        vehicle_id=vehicle_id,
        since=since,
    )


async def evaluate_overspeed(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    device_id: uuid.UUID,
    position_id: uuid.UUID,
    fix_time: datetime,
    speed_kmh: float | None,
) -> int:
    """Create overspeed alerts for one newer fix. Runs under tenant RLS."""
    if speed_kmh is None or not math.isfinite(speed_kmh):
        return 0
    occurred_at = _utc(fix_time)
    speed = float(speed_kmh)
    rules = await repo.list_active_rules_for_type(
        session, tenant_id=tenant_id, alert_type="overspeed", vehicle_id=vehicle_id
    )
    alerts: list[Alert] = []
    trip_id: uuid.UUID | None = None
    trip_loaded = False
    for rule in rules:
        parsed = _threshold(rule, "speed_kmh")
        if parsed is None:
            continue
        limit, raw_limit = parsed
        if speed <= limit:
            continue
        if await _in_cooldown(
            session,
            tenant_id=tenant_id,
            rule=rule,
            vehicle_id=vehicle_id,
            occurred_at=occurred_at,
        ):
            continue
        if not trip_loaded:
            trip = await trips_repo.get_ongoing_trip(
                session, tenant_id=tenant_id, vehicle_id=vehicle_id
            )
            trip_id = trip.id if trip is not None else None
            trip_loaded = True
        alerts.append(
            _new_alert(
                tenant_id=tenant_id,
                rule=rule,
                vehicle_id=vehicle_id,
                device_id=device_id,
                trip_id=trip_id,
                position_id=position_id,
                occurred_at=occurred_at,
                message=f"Speed {speed:.1f} km/h exceeded the {limit:g} km/h limit.",
                details={"speed_kmh": round(speed, 2), "threshold_kmh": raw_limit},
            )
        )
    if alerts:
        session.add_all(alerts)
        # Flush here so insert errors roll back inside the ingestion savepoint.
        await session.flush()
    return len(alerts)


async def evaluate_offline_alerts(*, now: datetime | None = None) -> int:
    """Scan devices with active offline rules in every active company.

    Returns the number of alerts created. One failing tenant is logged and
    does not stop the other tenants.
    """
    scan_time = _utc(now) if now is not None else datetime.now(timezone.utc)
    async with get_session_factory()() as lookup:
        result = await lookup.scalars(
            text("SELECT tenant_id FROM app_list_offline_rule_tenants()")
        )
        tenant_ids = list(result.all())

    total = 0
    for tenant_id in tenant_ids:
        async with get_session_factory()() as session:
            try:
                locked = await session.scalar(
                    text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"),
                    {"key": f"offline-alert-eval:{tenant_id}"},
                )
                if not locked:
                    await session.rollback()
                    continue
                await apply_db_context(session, tenant_id=tenant_id)
                created = await _evaluate_offline_for_tenant(
                    session, tenant_id=tenant_id, scan_time=scan_time
                )
                await session.commit()
                total += created
            except Exception:
                await session.rollback()
                logger.exception("Offline alert evaluation failed for tenant %s", tenant_id)
    return total


async def _evaluate_offline_for_tenant(
    session: AsyncSession, *, tenant_id: uuid.UUID, scan_time: datetime
) -> int:
    rules = await repo.list_active_rules_for_type(
        session, tenant_id=tenant_id, alert_type="offline"
    )
    if not rules:
        return 0
    devices = await repo.list_offline_candidates(session, tenant_id=tenant_id)
    alerts: list[Alert] = []
    for device, vehicle in devices:
        last_comm = _utc(device.last_communication_at)
        is_offline = False
        for rule in rules:
            if rule.vehicle_id is not None and rule.vehicle_id != vehicle.id:
                continue
            parsed = _threshold(rule, "offline_minutes")
            if parsed is None:
                continue
            minutes, raw_minutes = parsed
            occurred_at = last_comm + timedelta(minutes=minutes)
            if scan_time < occurred_at:
                continue
            is_offline = True
            if await _in_cooldown(
                session,
                tenant_id=tenant_id,
                rule=rule,
                vehicle_id=vehicle.id,
                occurred_at=occurred_at,
            ):
                continue
            alerts.append(
                _new_alert(
                    tenant_id=tenant_id,
                    rule=rule,
                    vehicle_id=vehicle.id,
                    device_id=device.id,
                    trip_id=None,
                    position_id=None,
                    occurred_at=occurred_at,
                    message=f"Device has been offline for at least {minutes:g} minutes.",
                    details={
                        "offline_minutes": raw_minutes,
                        "last_communication_at": _iso(last_comm),
                    },
                )
            )
        if is_offline:
            await tracking_repo.mark_current_position_offline(
                session,
                tenant_id=tenant_id,
                device_id=device.id,
                last_comm=last_comm,
                now=scan_time,
            )
    if alerts:
        session.add_all(alerts)
        await session.flush()
    return len(alerts)
