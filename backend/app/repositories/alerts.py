"""Tenant-scoped alert rule and alert queries.

Every query runs in an AsyncSession with the RLS tenant context. Explicit
tenant_id filters are added on top of RLS as defense in depth.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alerts import (
    Alert,
    AlertRule,
    AlertRuleGeofence,
    Notification,
    NotificationDeliveryLog,
)
from app.models.fleet import DeviceAssignment, GpsDevice, Vehicle
from app.models.geofences import Geofence
from app.models.tracking import CurrentPosition


def _rule_vehicle_join():
    return (
        (Vehicle.tenant_id == AlertRule.tenant_id) & (Vehicle.id == AlertRule.vehicle_id)
    )


def _alert_vehicle_join():
    return (Vehicle.tenant_id == Alert.tenant_id) & (Vehicle.id == Alert.vehicle_id)


async def get_rule(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    rule_id: uuid.UUID,
    include_deleted: bool = False,
    for_update: bool = False,
) -> AlertRule | None:
    conditions = [AlertRule.tenant_id == tenant_id, AlertRule.id == rule_id]
    if not include_deleted:
        conditions.append(AlertRule.deleted_at.is_(None))
    query = select(AlertRule).where(*conditions)
    if for_update:
        query = query.with_for_update()
    return await session.scalar(query)


async def get_rule_with_vehicle(
    session: AsyncSession, *, tenant_id: uuid.UUID, rule_id: uuid.UUID
) -> tuple[AlertRule, Vehicle | None] | None:
    row = (
        await session.execute(
            select(AlertRule, Vehicle)
            .outerjoin(Vehicle, _rule_vehicle_join())
            .where(
                AlertRule.tenant_id == tenant_id,
                AlertRule.id == rule_id,
                AlertRule.deleted_at.is_(None),
            )
        )
    ).first()
    return (row[0], row[1]) if row is not None else None


async def get_rule_by_name(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    name: str,
    exclude_rule_id: uuid.UUID | None = None,
) -> AlertRule | None:
    query = select(AlertRule).where(
        AlertRule.tenant_id == tenant_id,
        AlertRule.deleted_at.is_(None),
        func.lower(AlertRule.name) == name.strip().lower(),
    )
    if exclude_rule_id is not None:
        query = query.where(AlertRule.id != exclude_rule_id)
    return await session.scalar(query)


async def list_rules(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    alert_type: str | None,
    is_active: bool | None,
    vehicle_id: uuid.UUID | None,
    limit: int,
    offset: int,
) -> tuple[list[tuple[AlertRule, Vehicle | None]], int]:
    conditions = [AlertRule.tenant_id == tenant_id, AlertRule.deleted_at.is_(None)]
    if alert_type is not None:
        conditions.append(AlertRule.alert_type == alert_type)
    if is_active is not None:
        conditions.append(AlertRule.is_active.is_(is_active))
    if vehicle_id is not None:
        conditions.append(AlertRule.vehicle_id == vehicle_id)
    total = await session.scalar(
        select(func.count()).select_from(AlertRule).where(*conditions)
    )
    rows = await session.execute(
        select(AlertRule, Vehicle)
        .outerjoin(Vehicle, _rule_vehicle_join())
        .where(*conditions)
        .order_by(AlertRule.created_at.desc(), AlertRule.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [(row[0], row[1]) for row in rows.all()], int(total or 0)


async def list_active_rules_for_type(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    alert_type: str,
    vehicle_id: uuid.UUID | None = None,
) -> list[AlertRule]:
    conditions = [
        AlertRule.tenant_id == tenant_id,
        AlertRule.alert_type == alert_type,
        AlertRule.is_active.is_(True),
        AlertRule.deleted_at.is_(None),
    ]
    if vehicle_id is not None:
        conditions.append(
            or_(AlertRule.vehicle_id.is_(None), AlertRule.vehicle_id == vehicle_id)
        )
    rows = await session.scalars(
        select(AlertRule)
        .where(*conditions)
        .order_by(AlertRule.created_at.asc(), AlertRule.id.asc())
    )
    return list(rows)


async def get_existing_geofence_ids(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    geofence_ids: list[uuid.UUID],
    for_update: bool = False,
) -> set[uuid.UUID]:
    if not geofence_ids:
        return set()
    stmt = select(Geofence.id).where(
        Geofence.tenant_id == tenant_id,
        Geofence.id.in_(geofence_ids),
        Geofence.deleted_at.is_(None),
    )
    if for_update:
        stmt = stmt.with_for_update()
    rows = await session.scalars(stmt)
    return set(rows)


async def count_rules_using_geofence(
    session: AsyncSession, *, tenant_id: uuid.UUID, geofence_id: uuid.UUID
) -> int:
    names = await list_rule_names_using_geofence(
        session, tenant_id=tenant_id, geofence_id=geofence_id
    )
    return len(names)


async def list_rule_names_using_geofence(
    session: AsyncSession, *, tenant_id: uuid.UUID, geofence_id: uuid.UUID
) -> list[str]:
    rows = await session.execute(
        select(AlertRule.name)
        .join(
            AlertRuleGeofence,
            (AlertRuleGeofence.tenant_id == AlertRule.tenant_id)
            & (AlertRuleGeofence.rule_id == AlertRule.id),
        )
        .where(
            AlertRule.tenant_id == tenant_id,
            AlertRule.deleted_at.is_(None),
            AlertRuleGeofence.tenant_id == tenant_id,
            AlertRuleGeofence.geofence_id == geofence_id,
        )
        .order_by(AlertRule.name.asc(), AlertRule.id.asc())
    )
    return [str(name) for name in rows.scalars().all()]


async def get_rule_geofences(
    session: AsyncSession, *, tenant_id: uuid.UUID, rule_ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[tuple[uuid.UUID, str, bool, bool]]]:
    """Return {rule_id: [(geofence_id, name, is_active, is_deleted), ...]} for scoped rules."""
    if not rule_ids:
        return {}
    rows = await session.execute(
        select(
            AlertRuleGeofence.rule_id,
            Geofence.id,
            Geofence.name,
            Geofence.is_active,
            Geofence.deleted_at.is_not(None),
        )
        .join(
            Geofence,
            (Geofence.tenant_id == AlertRuleGeofence.tenant_id)
            & (Geofence.id == AlertRuleGeofence.geofence_id),
        )
        .where(
            AlertRuleGeofence.tenant_id == tenant_id,
            AlertRuleGeofence.rule_id.in_(rule_ids),
        )
        .order_by(Geofence.name.asc(), Geofence.id.asc())
    )
    result: dict[uuid.UUID, list[tuple[uuid.UUID, str, bool, bool]]] = {}
    for rule_id, geofence_id, name, is_active, is_deleted in rows.all():
        result.setdefault(rule_id, []).append((geofence_id, name, is_active, is_deleted))
    return result


async def replace_rule_geofences(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    rule_id: uuid.UUID,
    geofence_ids: list[uuid.UUID],
) -> None:
    await session.execute(
        delete(AlertRuleGeofence).where(
            AlertRuleGeofence.tenant_id == tenant_id,
            AlertRuleGeofence.rule_id == rule_id,
        )
    )
    await session.flush()
    for geofence_id in geofence_ids:
        session.add(
            AlertRuleGeofence(
                tenant_id=tenant_id, rule_id=rule_id, geofence_id=geofence_id
            )
        )


async def has_alert_since(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    rule_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    since: datetime,
    geofence_id: uuid.UUID | None = None,
) -> bool:
    conditions = [
        Alert.tenant_id == tenant_id,
        Alert.rule_id == rule_id,
        Alert.vehicle_id == vehicle_id,
        Alert.occurred_at >= since,
    ]
    if geofence_id is not None:
        conditions.append(Alert.details["geofence_id"].astext == str(geofence_id))
    alert_id = await session.scalar(select(Alert.id).where(*conditions).limit(1))
    return alert_id is not None


async def list_offline_candidates(
    session: AsyncSession, *, tenant_id: uuid.UUID
) -> list[tuple[GpsDevice, Vehicle]]:
    """Active assigned devices that have communicated at least once."""
    rows = await session.execute(
        select(GpsDevice, Vehicle)
        .join(
            DeviceAssignment,
            (DeviceAssignment.tenant_id == GpsDevice.tenant_id)
            & (DeviceAssignment.device_id == GpsDevice.id)
            & DeviceAssignment.unassigned_at.is_(None),
        )
        .join(
            Vehicle,
            (Vehicle.tenant_id == GpsDevice.tenant_id)
            & (Vehicle.id == DeviceAssignment.vehicle_id),
        )
        .where(
            GpsDevice.tenant_id == tenant_id,
            GpsDevice.status == "active",
            GpsDevice.deleted_at.is_(None),
            GpsDevice.last_communication_at.is_not(None),
            Vehicle.deleted_at.is_(None),
        )
    )
    return [(row[0], row[1]) for row in rows.all()]


async def list_stoppage_candidates(
    session: AsyncSession, *, tenant_id: uuid.UUID
) -> list[tuple[CurrentPosition, Vehicle]]:
    """Active assigned vehicles whose current position is stopped."""
    rows = await session.execute(
        select(CurrentPosition, Vehicle)
        .join(
            Vehicle,
            (Vehicle.tenant_id == CurrentPosition.tenant_id)
            & (Vehicle.id == CurrentPosition.vehicle_id),
        )
        .join(
            GpsDevice,
            (GpsDevice.tenant_id == CurrentPosition.tenant_id)
            & (GpsDevice.id == CurrentPosition.device_id),
        )
        .where(
            CurrentPosition.tenant_id == tenant_id,
            CurrentPosition.vehicle_id.is_not(None),
            CurrentPosition.status == "stopped",
            CurrentPosition.stopped_since.is_not(None),
            Vehicle.deleted_at.is_(None),
            GpsDevice.status == "active",
            GpsDevice.deleted_at.is_(None),
        )
    )
    return [(row[0], row[1]) for row in rows.all()]


async def list_notifications_for_alert(
    session: AsyncSession, *, tenant_id: uuid.UUID, alert_id: uuid.UUID
) -> list[Notification]:
    rows = await session.scalars(
        select(Notification)
        .where(
            Notification.tenant_id == tenant_id,
            Notification.alert_id == alert_id,
        )
        .order_by(Notification.created_at.asc(), Notification.id.asc())
    )
    return list(rows)


async def list_delivery_logs_for_notifications(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    notification_ids: list[uuid.UUID],
) -> list[NotificationDeliveryLog]:
    if not notification_ids:
        return []
    rows = await session.scalars(
        select(NotificationDeliveryLog)
        .where(
            NotificationDeliveryLog.tenant_id == tenant_id,
            NotificationDeliveryLog.notification_id.in_(notification_ids),
        )
        .order_by(
            NotificationDeliveryLog.attempted_at.asc(),
            NotificationDeliveryLog.attempt.asc(),
            NotificationDeliveryLog.id.asc(),
        )
    )
    return list(rows)


async def get_alert_with_vehicle(
    session: AsyncSession, *, tenant_id: uuid.UUID, alert_id: uuid.UUID
) -> tuple[Alert, Vehicle | None] | None:
    row = (
        await session.execute(
            select(Alert, Vehicle)
            .outerjoin(Vehicle, _alert_vehicle_join())
            .where(Alert.tenant_id == tenant_id, Alert.id == alert_id)
        )
    ).first()
    return (row[0], row[1]) if row is not None else None


async def get_alert_for_update(
    session: AsyncSession, *, tenant_id: uuid.UUID, alert_id: uuid.UUID
) -> Alert | None:
    return await session.scalar(
        select(Alert)
        .where(Alert.tenant_id == tenant_id, Alert.id == alert_id)
        .with_for_update()
    )


async def list_alerts(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    status: str | None,
    alert_type: str | None,
    alert_types: list[str] | None,
    vehicle_id: uuid.UUID | None,
    from_time: datetime | None,
    to_time: datetime | None,
    limit: int,
    offset: int,
) -> tuple[list[tuple[Alert, Vehicle | None]], int]:
    conditions = [Alert.tenant_id == tenant_id]
    if status is not None:
        conditions.append(Alert.status == status)
    if alert_type is not None:
        conditions.append(Alert.alert_type == alert_type)
    if alert_types is not None:
        conditions.append(Alert.alert_type.in_(alert_types))
    if vehicle_id is not None:
        conditions.append(Alert.vehicle_id == vehicle_id)
    if from_time is not None:
        conditions.append(Alert.occurred_at >= from_time)
    if to_time is not None:
        conditions.append(Alert.occurred_at <= to_time)
    total = await session.scalar(select(func.count()).select_from(Alert).where(*conditions))
    rows = await session.execute(
        select(Alert, Vehicle)
        .outerjoin(Vehicle, _alert_vehicle_join())
        .where(*conditions)
        .order_by(Alert.occurred_at.desc(), Alert.id.desc())
        .limit(limit)
        .offset(offset)
    )
    return [(row[0], row[1]) for row in rows.all()], int(total or 0)
