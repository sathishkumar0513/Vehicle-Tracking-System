"""Live tracking WebSocket helpers: token auth, subscription filtering, position polling.

Each database call opens its own session and sets the tenant RLS context from
the authenticated principal. Vehicle IDs are always intersected with the
tenant's active vehicles, so a socket can never subscribe to another tenant's
vehicle or to an archived vehicle.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from app.core.db import apply_db_context, get_session_factory
from app.models.alerts import Alert
from app.models.tracking import CurrentPosition
from app.repositories import tracking as tracking_repo
from app.services.principal_service import (
    Principal,
    PrincipalAuthError,
    resolve_principal,
)

WS_CLOSE_UNAUTHENTICATED = 4401
WS_CLOSE_FORBIDDEN = 4403
REQUIRED_PERMISSION = "tracking.read"
MAX_ALERTS_PER_POLL = 100


class TrackingSocketAuthError(Exception):
    """Socket authentication failure with the WebSocket close code to use."""

    def __init__(self, close_code: int, reason: str) -> None:
        self.close_code = close_code
        self.reason = reason
        super().__init__(reason)


async def authenticate_tracking_socket(
    token: str, company_id: uuid.UUID | None = None
) -> Principal:
    """Validate token, membership, company status and tracking.read for a socket."""
    async with get_session_factory()() as session:
        try:
            principal = await resolve_principal(session, token, company_id=company_id)
        except PrincipalAuthError as exc:
            close_code = (
                WS_CLOSE_UNAUTHENTICATED if exc.status_code == 401 else WS_CLOSE_FORBIDDEN
            )
            raise TrackingSocketAuthError(close_code, exc.message) from None
    if principal.tenant_id is None:
        raise TrackingSocketAuthError(WS_CLOSE_FORBIDDEN, "No active company is selected.")
    if REQUIRED_PERMISSION not in principal.permissions:
        raise TrackingSocketAuthError(
            WS_CLOSE_FORBIDDEN, "You do not have permission to view tracking."
        )
    return principal


async def authorize_vehicle_ids(
    principal: Principal, requested_ids: set[uuid.UUID]
) -> set[uuid.UUID]:
    if principal.tenant_id is None or not requested_ids:
        return set()
    async with get_session_factory()() as session:
        await apply_db_context(
            session,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            is_platform_admin=principal.is_platform_admin,
        )
        return await tracking_repo.list_authorized_vehicle_ids(
            session, tenant_id=principal.tenant_id, vehicle_ids=requested_ids
        )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _iso_utc(value: datetime) -> str:
    return _as_utc(value).isoformat().replace("+00:00", "Z")


@dataclass(frozen=True)
class AlertEvent:
    """One alert for a subscribed vehicle, with the cursor fields for polling."""

    alert_id: uuid.UUID
    created_at: datetime
    payload: dict[str, Any]


def alert_message(row: Alert) -> dict[str, Any]:
    return {
        "type": "alert",
        "id": str(row.id),
        "vehicle_id": str(row.vehicle_id) if row.vehicle_id is not None else None,
        "device_id": str(row.device_id) if row.device_id is not None else None,
        "trip_id": str(row.trip_id) if row.trip_id is not None else None,
        "rule_id": str(row.rule_id) if row.rule_id is not None else None,
        "alert_type": row.alert_type,
        "severity": row.severity,
        "status": row.status,
        "occurred_at": _iso_utc(row.occurred_at),
        "position_id": str(row.position_id) if row.position_id is not None else None,
        "message": row.message,
        "details": dict(row.details or {}),
        "created_at": _iso_utc(row.created_at),
    }


def position_message(row: CurrentPosition) -> dict[str, Any]:
    return {
        "type": "position",
        "vehicle_id": str(row.vehicle_id),
        "fix_time": _iso_utc(row.fix_time),
        "latitude": row.latitude,
        "longitude": row.longitude,
        "speed_kmh": row.speed,
        "course": row.course,
        "ignition": row.ignition,
        "status": row.status,
    }


async def load_position_states(
    principal: Principal, vehicle_ids: set[uuid.UUID]
) -> dict[uuid.UUID, dict[str, Any]]:
    if principal.tenant_id is None or not vehicle_ids:
        return {}
    async with get_session_factory()() as session:
        await apply_db_context(
            session,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            is_platform_admin=principal.is_platform_admin,
        )
        rows = await tracking_repo.list_current_states(
            session, tenant_id=principal.tenant_id, vehicle_ids=vehicle_ids
        )
    return {
        row.vehicle_id: position_message(row)
        for row in rows
        if row.vehicle_id is not None
    }


async def load_alert_events(
    principal: Principal,
    vehicle_ids: set[uuid.UUID],
    after_time: datetime,
    after_id: uuid.UUID | None,
) -> list[AlertEvent]:
    """Alerts after the cursor for the subscribed active vehicles."""
    if principal.tenant_id is None or not vehicle_ids:
        return []
    async with get_session_factory()() as session:
        await apply_db_context(
            session,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            is_platform_admin=principal.is_platform_admin,
        )
        rows = await tracking_repo.list_alerts_since(
            session,
            tenant_id=principal.tenant_id,
            vehicle_ids=vehicle_ids,
            after_time=after_time,
            after_id=after_id,
            limit=MAX_ALERTS_PER_POLL,
        )
    return [
        AlertEvent(
            alert_id=row.id,
            created_at=_as_utc(row.created_at),
            payload=alert_message(row),
        )
        for row in rows
    ]
