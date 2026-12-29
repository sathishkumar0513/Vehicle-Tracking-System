"""Automatic alert evaluation for position and device-state rules.

Position rules run inside the position ingestion transaction for each newer
fix of an assigned device: `overspeed` above a threshold and state transitions
`ignition_on`, `ignition_off` and `power_disconnect` (the first fix for a device
has no previous state, so it never creates a transition alert).

Periodic rules run in `app.workers.alert_worker`: it lists tenants with active
rules through SECURITY DEFINER functions, then evaluates each tenant in its own
transaction with the tenant RLS context.

- `offline`: when `now - last_communication_at >= offline_minutes`, the worker
  also marks `current_positions.status` as `offline`; the next fix restores the
  derived movement status.
- `unusual_stoppage`: when `now - stopped_since >= stoppage_minutes`, where
  `stopped_since` is the start of the current stop run tracked on
  `current_positions`.

Cooldown is per rule and vehicle: a new alert is suppressed when an alert for
the same rule and vehicle already exists with `occurred_at` at or after
`candidate occurred_at - cooldown_seconds`.

Every new alert gets notification records in the same transaction
(`app.services.notification_service`).
"""

from __future__ import annotations

import logging
import math
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import apply_db_context, get_session_factory
from app.models.alerts import Alert, AlertRule
from app.repositories import alerts as repo
from app.repositories import tracking as tracking_repo
from app.repositories import trips as trips_repo
from app.services import geofence_service, notification_service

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


async def _store_alerts(session: AsyncSession, alerts: list[Alert]) -> None:
    """Insert alerts, flush so IDs exist, and add their notification records."""
    if not alerts:
        return
    session.add_all(alerts)
    # Flush here so insert errors roll back inside the ingestion savepoint and
    # notification rows can reference the alert IDs.
    await session.flush()
    notification_service.add_alert_notifications(session, alerts)


async def _in_cooldown(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    rule: AlertRule,
    vehicle_id: uuid.UUID,
    occurred_at: datetime,
    geofence_id: uuid.UUID | None = None,
) -> bool:
    """True when this rule and vehicle already alerted inside the cooldown window.

    Geofence alerts also key the cooldown on the geofence, so one rule keeps a
    separate cooldown for each geofence.
    """
    since = occurred_at - timedelta(seconds=rule.cooldown_seconds)
    return await repo.has_alert_since(
        session,
        tenant_id=tenant_id,
        rule_id=rule.id,
        vehicle_id=vehicle_id,
        since=since,
        geofence_id=geofence_id,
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
    await _store_alerts(session, alerts)
    return len(alerts)


def _state_changes(
    *,
    previous_ignition: bool | None,
    ignition: bool | None,
    previous_external_power: bool | None,
    external_power: bool | None,
) -> list[tuple[str, str, dict[str, Any]]]:
    """Return (alert_type, message, details) for reported state transitions."""
    changes: list[tuple[str, str, dict[str, Any]]] = []
    if previous_ignition is False and ignition is True:
        changes.append(("ignition_on", "Ignition turned on.", {"ignition": True}))
    if previous_ignition is True and ignition is False:
        changes.append(("ignition_off", "Ignition turned off.", {"ignition": False}))
    if previous_external_power is True and external_power is False:
        changes.append(
            (
                "power_disconnect",
                "External power disconnected.",
                {"external_power": False},
            )
        )
    return changes


async def evaluate_state_changes(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    device_id: uuid.UUID,
    position_id: uuid.UUID,
    fix_time: datetime,
    previous_ignition: bool | None,
    ignition: bool | None,
    previous_external_power: bool | None,
    external_power: bool | None,
) -> int:
    """Create ignition and power alerts for one newer fix. Runs under tenant RLS."""
    changes = _state_changes(
        previous_ignition=previous_ignition,
        ignition=ignition,
        previous_external_power=previous_external_power,
        external_power=external_power,
    )
    if not changes:
        return 0
    occurred_at = _utc(fix_time)
    alerts: list[Alert] = []
    trip_id: uuid.UUID | None = None
    trip_loaded = False
    for alert_type, message, details in changes:
        rules = await repo.list_active_rules_for_type(
            session,
            tenant_id=tenant_id,
            alert_type=alert_type,
            vehicle_id=vehicle_id,
        )
        for rule in rules:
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
                    message=message,
                    details=details,
                )
            )
    await _store_alerts(session, alerts)
    return len(alerts)


async def evaluate_device_online(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    device_id: uuid.UUID,
    position_id: uuid.UUID,
    fix_time: datetime,
    is_device_online: bool = False,
) -> int:
    """Create device-online alerts for one newer fix. Runs under tenant RLS."""
    if not is_device_online:
        return 0
    occurred_at = _utc(fix_time)
    rules = await repo.list_active_rules_for_type(
        session, tenant_id=tenant_id, alert_type="device_online", vehicle_id=vehicle_id
    )
    alerts: list[Alert] = []
    trip_id: uuid.UUID | None = None
    trip_loaded = False
    for rule in rules:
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
                message="Device is back online.",
                details={"device_online": True},
            )
        )
    await _store_alerts(session, alerts)
    return len(alerts)


async def evaluate_emergency(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    device_id: uuid.UUID,
    position_id: uuid.UUID,
    fix_time: datetime,
    is_emergency: bool,
) -> int:
    """Create emergency alerts for one newer fix. Runs under tenant RLS."""
    if not is_emergency:
        return 0
    occurred_at = _utc(fix_time)
    rules = await repo.list_active_rules_for_type(
        session, tenant_id=tenant_id, alert_type="emergency", vehicle_id=vehicle_id
    )
    alerts: list[Alert] = []
    trip_id: uuid.UUID | None = None
    trip_loaded = False
    for rule in rules:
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
                message="Emergency alert reported by the device.",
                details={"emergency": True},
            )
        )
    await _store_alerts(session, alerts)
    return len(alerts)


async def evaluate_position_alerts(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    device_id: uuid.UUID,
    position_id: uuid.UUID,
    fix_time: datetime,
    speed_kmh: float | None,
    previous_ignition: bool | None,
    ignition: bool | None,
    previous_external_power: bool | None,
    external_power: bool | None,
    emergency: bool = False,
    device_online: bool = False,
) -> int:
    """Evaluate overspeed, state-transition, emergency and device-online rules for one newer fix."""
    created = 0
    if speed_kmh is not None:
        created += await evaluate_overspeed(
            session,
            tenant_id=tenant_id,
            vehicle_id=vehicle_id,
            device_id=device_id,
            position_id=position_id,
            fix_time=fix_time,
            speed_kmh=speed_kmh,
        )
    created += await evaluate_state_changes(
        session,
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        device_id=device_id,
        position_id=position_id,
        fix_time=fix_time,
        previous_ignition=previous_ignition,
        ignition=ignition,
        previous_external_power=previous_external_power,
        external_power=external_power,
    )
    created += await evaluate_emergency(
        session,
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        device_id=device_id,
        position_id=position_id,
        fix_time=fix_time,
        is_emergency=emergency,
    )
    created += await evaluate_device_online(
        session,
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        device_id=device_id,
        position_id=position_id,
        fix_time=fix_time,
        is_device_online=device_online,
    )
    return created


async def _evaluate_rule_tenants(
    *,
    lookup_sql: str,
    lock_prefix: str,
    scan_time: datetime,
    evaluate: Callable[..., Awaitable[int]],
) -> int:
    """Run `evaluate` once per active tenant returned by `lookup_sql`."""
    # lookup_sql is an internal SQL constant, never request input.
    async with get_session_factory()() as lookup:
        result = await lookup.scalars(text(lookup_sql))
        tenant_ids = list(result.all())

    total = 0
    for tenant_id in tenant_ids:
        async with get_session_factory()() as session:
            try:
                locked = await session.scalar(
                    text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"),
                    {"key": f"{lock_prefix}:{tenant_id}"},
                )
                if not locked:
                    await session.rollback()
                    continue
                await apply_db_context(session, tenant_id=tenant_id)
                created = await evaluate(
                    session, tenant_id=tenant_id, scan_time=scan_time
                )
                await session.commit()
                total += created
            except Exception:
                await session.rollback()
                logger.exception(
                    "%s evaluation failed for tenant %s", lock_prefix, tenant_id
                )
    return total


async def evaluate_offline_alerts(*, now: datetime | None = None) -> int:
    """Scan devices with active offline rules in every active company.

    Returns the number of alerts created.
    """
    scan_time = _utc(now) if now is not None else datetime.now(timezone.utc)
    return await _evaluate_rule_tenants(
        lookup_sql="SELECT tenant_id FROM app_list_offline_rule_tenants()",
        lock_prefix="offline-alert-eval",
        scan_time=scan_time,
        evaluate=_evaluate_offline_for_tenant,
    )


async def evaluate_stoppage_alerts(*, now: datetime | None = None) -> int:
    """Scan stopped vehicles with active stoppage rules in every active company.

    Returns the number of alerts created.
    """
    scan_time = _utc(now) if now is not None else datetime.now(timezone.utc)
    return await _evaluate_rule_tenants(
        lookup_sql="SELECT tenant_id FROM app_list_stoppage_rule_tenants()",
        lock_prefix="stoppage-alert-eval",
        scan_time=scan_time,
        evaluate=_evaluate_stoppage_for_tenant,
    )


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
    await _store_alerts(session, alerts)
    return len(alerts)


async def _evaluate_stoppage_for_tenant(
    session: AsyncSession, *, tenant_id: uuid.UUID, scan_time: datetime
) -> int:
    rules = await repo.list_active_rules_for_type(
        session, tenant_id=tenant_id, alert_type="unusual_stoppage"
    )
    if not rules:
        return 0
    candidates = await repo.list_stoppage_candidates(session, tenant_id=tenant_id)
    alerts: list[Alert] = []
    for position, vehicle in candidates:
        stopped_since = _utc(position.stopped_since)
        for rule in rules:
            if rule.vehicle_id is not None and rule.vehicle_id != vehicle.id:
                continue
            parsed = _threshold(rule, "stoppage_minutes")
            if parsed is None:
                continue
            minutes, raw_minutes = parsed
            occurred_at = stopped_since + timedelta(minutes=minutes)
            if scan_time < occurred_at:
                continue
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
                    device_id=position.device_id,
                    trip_id=None,
                    position_id=None,
                    occurred_at=occurred_at,
                    message=(
                        f"Vehicle has been stopped for at least {minutes:g} minutes."
                    ),
                    details={
                        "stoppage_minutes": raw_minutes,
                        "stopped_since": _iso(stopped_since),
                    },
                )
            )
    await _store_alerts(session, alerts)
    return len(alerts)


async def evaluate_geofence_alerts(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    device_id: uuid.UUID,
    position_id: uuid.UUID,
    fix_time: datetime,
    latitude: float,
    longitude: float,
) -> int:
    """Evaluate geofence entry/exit alerts for one newer fix."""
    geofences = await geofence_service.list_geofences(session, tenant_id=tenant_id, vehicle_id=vehicle_id)
    active_geofences = [g for g in geofences if g.is_active]
    if not active_geofences:
        return 0

    occurred_at = _utc(fix_time)
    alerts: list[Alert] = []
    trip_id: uuid.UUID | None = None
    trip_loaded = False

    for geofence in active_geofences:
        new_inside = geofence_service.is_inside(geofence, latitude, longitude)
        state = await geofence_service.get_state(session, tenant_id=tenant_id, vehicle_id=vehicle_id, geofence_id=geofence.id)
        previous_inside = bool(state.inside) if state is not None else False
        if new_inside == previous_inside:
            continue

        alert_type = "geofence_entry" if new_inside else "geofence_exit"
        message = f"Vehicle entered geofence {geofence.name}." if new_inside else f"Vehicle exited geofence {geofence.name}."
        rules = await repo.list_active_rules_for_type(session, tenant_id=tenant_id, alert_type=alert_type, vehicle_id=vehicle_id)
        scoped = await repo.get_rule_geofences(
            session, tenant_id=tenant_id, rule_ids=[rule.id for rule in rules]
        )
        for rule in rules:
            rule_scope = {gid for gid, _, _, _ in scoped.get(rule.id, [])}
            if rule_scope and geofence.id not in rule_scope:
                continue
            if await _in_cooldown(
                session,
                tenant_id=tenant_id,
                rule=rule,
                vehicle_id=vehicle_id,
                occurred_at=occurred_at,
                geofence_id=geofence.id,
            ):
                continue
            if not trip_loaded:
                trip = await trips_repo.get_ongoing_trip(session, tenant_id=tenant_id, vehicle_id=vehicle_id)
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
                    message=message,
                    details={"geofence_id": str(geofence.id), "geofence_name": geofence.name},
                )
            )

        await geofence_service.set_state(session, tenant_id=tenant_id, vehicle_id=vehicle_id, geofence_id=geofence.id, inside=new_inside)

    await _store_alerts(session, alerts)
    return len(alerts)
