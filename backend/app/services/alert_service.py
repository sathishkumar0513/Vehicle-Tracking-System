"""Alert rules and alert workflow services.

Automatic alert evaluation lives in `app.services.alert_evaluation`. This
module manages rule definitions and the alert lifecycle: list, detail,
acknowledge and resolve. All queries run under tenant RLS.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import api_error
from app.core.request_meta import RequestMeta
from app.models.alerts import Alert, AlertRule, Notification, NotificationDeliveryLog
from app.models.fleet import Vehicle
from app.repositories import alerts as repo
from app.repositories import audit as audit_repo
from app.repositories import fleet as fleet_repo
from app.schemas.alert import (
    ALERT_STATUSES,
    ALERT_TYPES,
    AlertRead,
    AlertRuleCreate,
    AlertRuleRead,
    AlertRuleUpdate,
    NotificationDeliveryLogRead,
    NotificationRead,
)
from app.schemas.common import Page

GEOFENCE_ALERT_TYPES = ("geofence_entry", "geofence_exit")

# alert_type -> (threshold key, minimum, maximum, minimum is exclusive)
THRESHOLD_RULES: dict[str, tuple[str, float, float, bool]] = {
    "overspeed": ("speed_kmh", 0.0, 300.0, True),
    "offline": ("offline_minutes", 1.0, 10080.0, False),
    "unusual_stoppage": ("stoppage_minutes", 1.0, 10080.0, False),
}


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _normalize_type_filter(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized not in ALERT_TYPES:
        raise api_error(
            400,
            "invalid_alert_type",
            f"Type must be one of: {', '.join(ALERT_TYPES)}.",
        )
    return normalized


def _normalize_status_filter(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip().lower()
    if normalized not in ALERT_STATUSES:
        raise api_error(
            400,
            "invalid_status",
            f"Status must be one of: {', '.join(ALERT_STATUSES)}.",
        )
    return normalized


def _validate_threshold(alert_type: str, threshold: dict[str, Any]) -> dict[str, Any]:
    rule = THRESHOLD_RULES.get(alert_type)
    if rule is None:
        if threshold:
            raise api_error(
                400,
                "invalid_threshold",
                f"{alert_type} rules do not accept threshold keys.",
            )
        return {}
    key, minimum, maximum, exclusive_min = rule
    extra = set(threshold) - {key}
    if extra:
        raise api_error(
            400,
            "invalid_threshold",
            f"{alert_type} rules accept only `{key}` in threshold.",
        )
    if key not in threshold:
        raise api_error(
            400,
            "invalid_threshold",
            f"`{key}` is required for {alert_type} rules.",
        )
    value = threshold[key]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise api_error(400, "invalid_threshold", f"`{key}` must be a number.")
    try:
        numeric = float(value)
    except OverflowError:
        raise api_error(400, "invalid_threshold", f"`{key}` is out of range.") from None
    if not math.isfinite(numeric):
        raise api_error(400, "invalid_threshold", f"`{key}` must be a finite number.")
    if exclusive_min:
        valid = minimum < numeric <= maximum
        bound = f"greater than {minimum:g} and at most {maximum:g}"
    else:
        valid = minimum <= numeric <= maximum
        bound = f"between {minimum:g} and {maximum:g}"
    if not valid:
        raise api_error(400, "invalid_threshold", f"`{key}` must be {bound}.")
    return {key: value if isinstance(value, int) else numeric}


async def _validate_geofence_scope(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    alert_type: str,
    geofence_ids: list[uuid.UUID] | None,
) -> list[uuid.UUID]:
    requested = list(dict.fromkeys(geofence_ids or []))
    if alert_type not in GEOFENCE_ALERT_TYPES:
        if requested:
            raise api_error(
                400,
                "invalid_geofence_scope",
                "Geofence scope applies only to geofence_entry and geofence_exit rules.",
            )
        return []
    existing = await repo.get_existing_geofence_ids(
        session, tenant_id=tenant_id, geofence_ids=requested, for_update=True
    )
    if len(existing) != len(requested):
        raise api_error(404, "not_found", "Geofence not found.")
    return requested


def _rule_geofence_ids(
    geofences: list[tuple[uuid.UUID, str, bool, bool]],
) -> list[uuid.UUID]:
    return [geofence_id for geofence_id, _, _, is_deleted in geofences if not is_deleted]


def _rule_snapshot(rule: AlertRule, geofence_ids: list[uuid.UUID]) -> dict[str, Any]:
    return {
        "name": rule.name,
        "description": rule.description,
        "alert_type": rule.alert_type,
        "severity": rule.severity,
        "vehicle_id": str(rule.vehicle_id) if rule.vehicle_id is not None else None,
        "geofence_ids": sorted(str(geofence_id) for geofence_id in geofence_ids),
        "threshold": dict(rule.threshold or {}),
        "cooldown_seconds": rule.cooldown_seconds,
        "is_active": rule.is_active,
    }


def _rule_read(
    rule: AlertRule,
    vehicle: Vehicle | None,
    geofences: list[tuple[uuid.UUID, str, bool, bool]],
) -> AlertRuleRead:
    live = [row for row in geofences if not row[3]]
    return AlertRuleRead(
        id=rule.id,
        name=rule.name,
        description=rule.description,
        alert_type=rule.alert_type,
        severity=rule.severity,
        vehicle_id=rule.vehicle_id,
        vehicle_registration_number=(
            vehicle.registration_number if vehicle is not None else None
        ),
        geofence_ids=_rule_geofence_ids(geofences),
        geofence_names=[name for _, name, _, _ in live],
        inactive_geofence_ids=[
            geofence_id for geofence_id, _, is_active, _ in live if not is_active
        ],
        deleted_geofence_ids=[
            geofence_id for geofence_id, _, _, is_deleted in geofences if is_deleted
        ],
        threshold=dict(rule.threshold or {}),
        cooldown_seconds=rule.cooldown_seconds,
        is_active=rule.is_active,
        created_by=rule.created_by,
        updated_by=rule.updated_by,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


def _alert_read(alert: Alert, vehicle: Vehicle | None) -> AlertRead:
    return AlertRead(
        id=alert.id,
        vehicle_id=alert.vehicle_id,
        registration_number=vehicle.registration_number if vehicle is not None else None,
        device_id=alert.device_id,
        trip_id=alert.trip_id,
        rule_id=alert.rule_id,
        alert_type=alert.alert_type,
        severity=alert.severity,
        status=alert.status,
        occurred_at=alert.occurred_at,
        position_id=alert.position_id,
        message=alert.message,
        details=dict(alert.details or {}),
        acknowledged_by=alert.acknowledged_by,
        acknowledged_at=alert.acknowledged_at,
        resolved_by=alert.resolved_by,
        resolved_at=alert.resolved_at,
        created_at=alert.created_at,
        updated_at=alert.updated_at,
    )


def _delivery_log_read(log: NotificationDeliveryLog) -> NotificationDeliveryLogRead:
    return NotificationDeliveryLogRead(
        id=log.id,
        channel=log.channel,
        provider=log.provider,
        attempt=log.attempt,
        status=log.status,
        provider_message_id=log.provider_message_id,
        error=log.error,
        attempted_at=log.attempted_at,
        created_at=log.created_at,
    )


def _notification_read(
    notification: Notification, logs: list[NotificationDeliveryLog]
) -> NotificationRead:
    return NotificationRead(
        id=notification.id,
        alert_id=notification.alert_id,
        channel=notification.channel,
        status=notification.status,
        attempts=notification.attempts,
        last_error=notification.last_error,
        sent_at=notification.sent_at,
        created_at=notification.created_at,
        updated_at=notification.updated_at,
        delivery_logs=[_delivery_log_read(log) for log in logs],
    )


# ---------- Alert rules ----------


async def create_rule(
    session: AsyncSession,
    payload: AlertRuleCreate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> AlertRuleRead:
    threshold = _validate_threshold(payload.alert_type, payload.threshold)
    vehicle: Vehicle | None = None
    if payload.vehicle_id is not None:
        vehicle = await fleet_repo.get_vehicle(session, payload.vehicle_id, tenant_id=tenant_id)
        if vehicle is None:
            raise api_error(404, "not_found", "Vehicle not found.")
    existing = await repo.get_rule_by_name(session, tenant_id=tenant_id, name=payload.name)
    if existing is not None:
        raise api_error(409, "name_exists", "An alert rule with this name already exists.")
    geofence_ids = await _validate_geofence_scope(
        session,
        tenant_id=tenant_id,
        alert_type=payload.alert_type,
        geofence_ids=payload.geofence_ids,
    )

    now = datetime.now(timezone.utc)
    rule = AlertRule(
        tenant_id=tenant_id,
        name=payload.name,
        description=payload.description,
        alert_type=payload.alert_type,
        severity=payload.severity,
        vehicle_id=payload.vehicle_id,
        threshold=threshold,
        cooldown_seconds=payload.cooldown_seconds,
        is_active=payload.is_active,
        created_by=actor_user_id,
        updated_by=actor_user_id,
        created_at=now,
        updated_at=now,
    )
    session.add(rule)
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(
            409, "name_exists", "An alert rule with this name already exists."
        ) from None
    await session.refresh(rule)
    if geofence_ids:
        await repo.replace_rule_geofences(
            session, tenant_id=tenant_id, rule_id=rule.id, geofence_ids=geofence_ids
        )
        await session.flush()

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="alert_rule.create",
        resource_type="alert_rule",
        resource_id=str(rule.id),
        after=_rule_snapshot(rule, geofence_ids),
        meta=meta,
    )
    geofences = await repo.get_rule_geofences(
        session, tenant_id=tenant_id, rule_ids=[rule.id]
    )
    return _rule_read(rule, vehicle, geofences.get(rule.id, []))


async def list_rules(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    alert_type: str | None,
    is_active: bool | None,
    vehicle_id: uuid.UUID | None,
    page: int,
    page_size: int,
) -> Page[AlertRuleRead]:
    type_value = _normalize_type_filter(alert_type)
    if (
        vehicle_id is not None
        and await fleet_repo.get_vehicle(session, vehicle_id, tenant_id=tenant_id, include_archived=True) is None
    ):
        raise api_error(404, "not_found", "Vehicle not found.")
    rows, total = await repo.list_rules(
        session,
        tenant_id=tenant_id,
        alert_type=type_value,
        is_active=is_active,
        vehicle_id=vehicle_id,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    scope = await repo.get_rule_geofences(
        session, tenant_id=tenant_id, rule_ids=[rule.id for rule, _ in rows]
    )
    return Page(
        items=[
            _rule_read(rule, vehicle, scope.get(rule.id, []))
            for rule, vehicle in rows
        ],
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_rule(session: AsyncSession, *, tenant_id: uuid.UUID, rule_id: uuid.UUID) -> AlertRuleRead:
    row = await repo.get_rule_with_vehicle(session, tenant_id=tenant_id, rule_id=rule_id)
    if row is None:
        raise api_error(404, "not_found", "Alert rule not found.")
    scope = await repo.get_rule_geofences(
        session, tenant_id=tenant_id, rule_ids=[rule_id]
    )
    return _rule_read(row[0], row[1], scope.get(rule_id, []))


async def update_rule(
    session: AsyncSession,
    rule_id: uuid.UUID,
    payload: AlertRuleUpdate,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> AlertRuleRead:
    rule = await repo.get_rule(
        session, tenant_id=tenant_id, rule_id=rule_id, for_update=True
    )
    if rule is None:
        raise api_error(404, "not_found", "Alert rule not found.")
    scope = await repo.get_rule_geofences(
        session, tenant_id=tenant_id, rule_ids=[rule.id]
    )
    geofence_ids = _rule_geofence_ids(scope.get(rule.id, []))
    before = _rule_snapshot(rule, geofence_ids)
    changes = payload.model_dump(exclude_unset=True)

    # Non-nullable fields: an explicit null is treated as "no change".
    for field in ("name", "alert_type", "severity", "threshold", "cooldown_seconds", "is_active"):
        if field in changes and changes[field] is None:
            changes.pop(field)

    if "description" in changes:
        rule.description = changes.pop("description")

    if "vehicle_id" in changes:
        new_vehicle_id = changes.pop("vehicle_id")
        if new_vehicle_id != rule.vehicle_id:
            if new_vehicle_id is not None:
                vehicle = await fleet_repo.get_vehicle(session, new_vehicle_id, tenant_id=tenant_id)
                if vehicle is None:
                    raise api_error(404, "not_found", "Vehicle not found.")
            rule.vehicle_id = new_vehicle_id

    if "name" in changes:
        new_name = changes.pop("name")
        if new_name.strip().lower() != rule.name.strip().lower():
            conflict = await repo.get_rule_by_name(
                session, tenant_id=tenant_id, name=new_name, exclude_rule_id=rule.id
            )
            if conflict is not None:
                raise api_error(
                    409, "name_exists", "An alert rule with this name already exists."
                )
        rule.name = new_name

    effective_type = changes.pop("alert_type", rule.alert_type)
    effective_threshold = _validate_threshold(
        effective_type, changes.pop("threshold", rule.threshold or {})
    )
    scope_changed = "geofence_ids" in changes
    if scope_changed:
        geofence_ids = await _validate_geofence_scope(
            session,
            tenant_id=tenant_id,
            alert_type=effective_type,
            geofence_ids=changes.pop("geofence_ids"),
        )
    elif geofence_ids and effective_type not in GEOFENCE_ALERT_TYPES:
        raise api_error(
            400,
            "invalid_geofence_scope",
            "Geofence scope applies only to geofence_entry and geofence_exit rules.",
        )
    rule.alert_type = effective_type
    rule.threshold = effective_threshold
    if "severity" in changes:
        rule.severity = changes.pop("severity")
    if "cooldown_seconds" in changes:
        rule.cooldown_seconds = changes.pop("cooldown_seconds")
    if "is_active" in changes:
        rule.is_active = changes.pop("is_active")

    now = datetime.now(timezone.utc)
    rule.updated_by = actor_user_id
    rule.updated_at = now
    try:
        await session.flush()
    except IntegrityError:
        await session.rollback()
        raise api_error(
            409, "name_exists", "An alert rule with this name already exists."
        ) from None
    await session.refresh(rule)
    if scope_changed:
        await repo.replace_rule_geofences(
            session, tenant_id=tenant_id, rule_id=rule.id, geofence_ids=geofence_ids
        )
        await session.flush()

    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="alert_rule.update",
        resource_type="alert_rule",
        resource_id=str(rule.id),
        before=before,
        after=_rule_snapshot(rule, geofence_ids),
        meta=meta,
    )
    row = await repo.get_rule_with_vehicle(session, tenant_id=tenant_id, rule_id=rule.id)
    if row is None:
        raise api_error(404, "not_found", "Alert rule not found.")
    scope = await repo.get_rule_geofences(
        session, tenant_id=tenant_id, rule_ids=[rule.id]
    )
    return _rule_read(row[0], row[1], scope.get(rule.id, []))


async def delete_rule(
    session: AsyncSession,
    rule_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> None:
    rule = await repo.get_rule(
        session, tenant_id=tenant_id, rule_id=rule_id, for_update=True
    )
    if rule is None:
        raise api_error(404, "not_found", "Alert rule not found.")
    scope = await repo.get_rule_geofences(
        session, tenant_id=tenant_id, rule_ids=[rule.id]
    )
    geofence_ids = _rule_geofence_ids(scope.get(rule.id, []))
    await repo.get_existing_geofence_ids(
        session, tenant_id=tenant_id, geofence_ids=geofence_ids, for_update=True
    )
    before = _rule_snapshot(rule, geofence_ids)
    now = datetime.now(timezone.utc)
    rule.deleted_at = now
    rule.is_active = False
    rule.updated_by = actor_user_id
    rule.updated_at = now
    await session.flush()
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="alert_rule.delete",
        resource_type="alert_rule",
        resource_id=str(rule.id),
        before=before,
        after=None,
        meta=meta,
    )


# ---------- Alerts ----------


async def list_alerts(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    status: str | None,
    alert_type: str | None,
    alert_types: list[str] | None = None,
    vehicle_id: uuid.UUID | None,
    from_time: datetime | None,
    to_time: datetime | None,
    page: int,
    page_size: int,
) -> Page[AlertRead]:
    status_value = _normalize_status_filter(status)
    type_value = _normalize_type_filter(alert_type)
    if (
        vehicle_id is not None
        and await fleet_repo.get_vehicle(session, vehicle_id, tenant_id=tenant_id, include_archived=True) is None
    ):
        raise api_error(404, "not_found", "Vehicle not found.")
    start = _utc(from_time) if from_time is not None else None
    end = _utc(to_time) if to_time is not None else None
    if start is not None and end is not None and end <= start:
        raise api_error(400, "invalid_time_range", "`to` must be later than `from`.")

    rows, total = await repo.list_alerts(
        session,
        tenant_id=tenant_id,
        status=status_value,
        alert_type=type_value,
        alert_types=alert_types,
        vehicle_id=vehicle_id,
        from_time=start,
        to_time=end,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return Page(
        items=[_alert_read(alert, vehicle) for alert, vehicle in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_alert(session: AsyncSession, *, tenant_id: uuid.UUID, alert_id: uuid.UUID) -> AlertRead:
    row = await repo.get_alert_with_vehicle(session, tenant_id=tenant_id, alert_id=alert_id)
    if row is None:
        raise api_error(404, "not_found", "Alert not found.")
    return _alert_read(*row)


async def list_alert_notifications(
    session: AsyncSession, *, tenant_id: uuid.UUID, alert_id: uuid.UUID
) -> list[NotificationRead]:
    if (
        await repo.get_alert_with_vehicle(
            session, tenant_id=tenant_id, alert_id=alert_id
        )
        is None
    ):
        raise api_error(404, "not_found", "Alert not found.")
    notifications = await repo.list_notifications_for_alert(
        session, tenant_id=tenant_id, alert_id=alert_id
    )
    logs = await repo.list_delivery_logs_for_notifications(
        session,
        tenant_id=tenant_id,
        notification_ids=[item.id for item in notifications],
    )
    grouped: dict[uuid.UUID, list[NotificationDeliveryLog]] = {}
    for log in logs:
        grouped.setdefault(log.notification_id, []).append(log)
    return [
        _notification_read(notification, grouped.get(notification.id, []))
        for notification in notifications
    ]


async def acknowledge_alert(
    session: AsyncSession,
    alert_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> AlertRead:
    alert = await repo.get_alert_for_update(session, tenant_id=tenant_id, alert_id=alert_id)
    if alert is None:
        raise api_error(404, "not_found", "Alert not found.")
    if alert.status != "open":
        raise api_error(
            409,
            "invalid_alert_state",
            "Only open alerts can be acknowledged.",
            details={"status": alert.status},
        )
    now = datetime.now(timezone.utc)
    alert.status = "acknowledged"
    alert.acknowledged_by = actor_user_id
    alert.acknowledged_at = now
    alert.updated_at = now
    await session.flush()
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="alert.acknowledge",
        resource_type="alert",
        resource_id=str(alert.id),
        before={"status": "open"},
        after={"status": "acknowledged"},
        meta=meta,
    )
    row = await repo.get_alert_with_vehicle(session, tenant_id=tenant_id, alert_id=alert_id)
    if row is None:
        raise api_error(404, "not_found", "Alert not found.")
    return _alert_read(*row)


async def resolve_alert(
    session: AsyncSession,
    alert_id: uuid.UUID,
    *,
    tenant_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    meta: RequestMeta,
) -> AlertRead:
    alert = await repo.get_alert_for_update(session, tenant_id=tenant_id, alert_id=alert_id)
    if alert is None:
        raise api_error(404, "not_found", "Alert not found.")
    if alert.status == "resolved":
        raise api_error(
            409,
            "invalid_alert_state",
            "Alert is already resolved.",
            details={"status": alert.status},
        )
    previous = alert.status
    now = datetime.now(timezone.utc)
    alert.status = "resolved"
    alert.resolved_by = actor_user_id
    alert.resolved_at = now
    alert.updated_at = now
    await session.flush()
    await audit_repo.add_audit_log(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="alert.resolve",
        resource_type="alert",
        resource_id=str(alert.id),
        before={"status": previous},
        after={"status": "resolved"},
        meta=meta,
    )
    row = await repo.get_alert_with_vehicle(session, tenant_id=tenant_id, alert_id=alert_id)
    if row is None:
        raise api_error(404, "not_found", "Alert not found.")
    return _alert_read(*row)
