"""Browser live tracking WebSocket (`/ws/tracking`).

Protocol (docs/API.md section 13):
- The first message must be an auth message within the auth timeout. The token
  is sent in the message body, never in the query string.
- subscribe replaces the set of vehicles; IDs are intersected with the tenant's
  active vehicles and every other ID is ignored.
- After subscribe, the stored current position is sent for each subscribed
  vehicle that has one, then again whenever that stored position changes.
- New alerts for subscribed vehicles (created after the subscribe message)
  are polled from `alerts` in the same tenant-RLS session and sent as
  `alert` messages, each alert once.
- Position and alert updates come from polling the database (default every
  1 s, tenant RLS context). This works while the Traccar consumer and the
  alert worker run in separate processes. Redis fan-out can replace polling
  later without changing the browser protocol.
- Token expiry and periodic re-validation close the socket when the token
  expires, the membership or company changes, or tracking.read is removed.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.config import get_settings
from app.services.principal_service import Principal
from app.services.tracking_live_service import (
    WS_CLOSE_UNAUTHENTICATED,
    AlertEvent,
    TrackingSocketAuthError,
    authenticate_tracking_socket,
    authorize_vehicle_ids,
    load_alert_events,
    load_position_states,
)

logger = logging.getLogger(__name__)

router = APIRouter()

MAX_MESSAGE_CHARS = 32_768
MAX_CLIENT_MESSAGES_PER_SECOND = 30
MAX_SUBSCRIBE_IDS = 500

AuthFn = Callable[[str, uuid.UUID | None], Awaitable[Principal]]
VehiclesFn = Callable[[Principal, set[uuid.UUID]], Awaitable[set[uuid.UUID]]]
StatesFn = Callable[
    [Principal, set[uuid.UUID]], Awaitable[dict[uuid.UUID, dict[str, Any]]]
]
AlertsFn = Callable[
    [Principal, set[uuid.UUID], datetime, uuid.UUID | None],
    Awaitable[list[AlertEvent]],
]


class TrackingSocket:
    def __init__(
        self,
        websocket: WebSocket,
        *,
        auth: AuthFn = authenticate_tracking_socket,
        vehicles: VehiclesFn = authorize_vehicle_ids,
        states: StatesFn = load_position_states,
        alerts: AlertsFn = load_alert_events,
        auth_timeout: float = 10.0,
        poll_interval: float = 1.0,
        revalidate_interval: float = 30.0,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._websocket = websocket
        self._auth = auth
        self._vehicles = vehicles
        self._states = states
        self._alerts = alerts
        self._auth_timeout = auth_timeout
        self._poll_interval = poll_interval
        self._revalidate_interval = revalidate_interval
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._token: str | None = None
        self._company_id: uuid.UUID | None = None
        self._subscribed: set[uuid.UUID] = set()
        self._last_sent: dict[uuid.UUID, dict[str, Any]] = {}
        self._alert_cursor: datetime | None = None
        self._alert_after_id: uuid.UUID | None = None
        self._last_revalidated: datetime | None = None
        self._rate_window_start = self._clock()
        self._rate_count = 0

    # ---------- helpers ----------

    @staticmethod
    def _parse_json(raw: str) -> dict[str, Any] | None:
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def _parse_uuid(value: Any) -> uuid.UUID | None:
        if not isinstance(value, str):
            return None
        try:
            return uuid.UUID(value)
        except ValueError:
            return None

    async def _close(self, code: int, reason: str = "") -> None:
        try:
            await self._websocket.close(code=code, reason=reason)
        except Exception:
            pass

    async def _send(self, payload: dict[str, Any]) -> bool:
        try:
            await self._websocket.send_json(payload)
            return True
        except Exception:
            return False

    def _token_expired(self, principal: Principal) -> bool:
        expires_at = principal.token_expires_at
        if expires_at is None:
            return False
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        return self._clock() >= expires_at

    def _allow_message(self) -> bool:
        now = self._clock()
        if (now - self._rate_window_start).total_seconds() >= 1.0:
            self._rate_window_start = now
            self._rate_count = 0
        self._rate_count += 1
        return self._rate_count <= MAX_CLIENT_MESSAGES_PER_SECOND

    # ---------- lifecycle ----------

    async def run(self) -> None:
        await self._websocket.accept()
        try:
            principal = await self._authenticate()
        except TrackingSocketAuthError as exc:
            await self._close(exc.close_code, exc.reason)
            return
        except WebSocketDisconnect:
            return
        self._last_revalidated = self._clock()

        try:
            while True:
                if self._token_expired(principal):
                    await self._close(WS_CLOSE_UNAUTHENTICATED, "Access token expired.")
                    return
                try:
                    raw = await asyncio.wait_for(
                        self._websocket.receive_text(), timeout=self._poll_interval
                    )
                except asyncio.TimeoutError:
                    raw = None
                except WebSocketDisconnect:
                    return

                if raw is not None:
                    if len(raw) > MAX_MESSAGE_CHARS:
                        await self._close(1009, "Message too large.")
                        return
                    if not self._allow_message():
                        await self._close(1008, "Too many messages.")
                        return
                    if not await self._handle_text(principal, raw):
                        return

                now = self._clock()
                if (
                    now - self._last_revalidated
                ).total_seconds() >= self._revalidate_interval:
                    self._last_revalidated = now
                    principal = await self._revalidate()
                    if principal is None:
                        return

                if self._subscribed and not await self._push_changes(principal):
                    return
        except WebSocketDisconnect:
            return
        except Exception:
            logger.exception("Tracking WebSocket failed unexpectedly.")
            await self._close(1011, "Internal server error.")

    async def _authenticate(self) -> Principal:
        try:
            raw = await asyncio.wait_for(
                self._websocket.receive_text(), timeout=self._auth_timeout
            )
        except asyncio.TimeoutError:
            raise TrackingSocketAuthError(
                WS_CLOSE_UNAUTHENTICATED, "Authentication timed out."
            ) from None
        if len(raw) > MAX_MESSAGE_CHARS:
            raise TrackingSocketAuthError(1009, "Message too large.")
        message = self._parse_json(raw)
        if message is None or message.get("type") != "auth":
            raise TrackingSocketAuthError(
                WS_CLOSE_UNAUTHENTICATED, "The first message must be an auth message."
            )
        token = message.get("token")
        if not isinstance(token, str) or not token.strip():
            raise TrackingSocketAuthError(
                WS_CLOSE_UNAUTHENTICATED, "The auth message must include a token."
            )
        company_id: uuid.UUID | None = None
        if message.get("company_id") is not None:
            company_id = self._parse_uuid(message.get("company_id"))
            if company_id is None:
                raise TrackingSocketAuthError(
                    WS_CLOSE_UNAUTHENTICATED, "The auth message has an invalid company_id."
                )
        try:
            principal = await self._auth(token.strip(), company_id)
        except TrackingSocketAuthError:
            raise
        except Exception:
            logger.exception("Tracking WebSocket authentication failed.")
            raise TrackingSocketAuthError(1011, "Internal server error.") from None
        self._token = token.strip()
        self._company_id = company_id
        return principal

    async def _revalidate(self) -> Principal | None:
        if self._token is None:
            await self._close(WS_CLOSE_UNAUTHENTICATED, "Authentication is required.")
            return None
        try:
            return await self._auth(self._token, self._company_id)
        except TrackingSocketAuthError as exc:
            await self._close(exc.close_code, exc.reason)
            return None
        except Exception:
            logger.exception("Tracking WebSocket re-validation failed.")
            await self._close(1011, "Internal server error.")
            return None

    # ---------- client messages ----------

    async def _handle_text(self, principal: Principal, raw: str) -> bool:
        message = self._parse_json(raw)
        if message is None:
            return True
        message_type = message.get("type")
        if message_type == "ping":
            return await self._send({"type": "pong"})
        if message_type == "subscribe":
            await self._subscribe(principal, message.get("vehicle_ids"))
        return True

    async def _subscribe(self, principal: Principal, raw_ids: Any) -> None:
        requested: set[uuid.UUID] = set()
        if isinstance(raw_ids, list):
            for item in raw_ids[:MAX_SUBSCRIBE_IDS]:
                parsed = self._parse_uuid(item)
                if parsed is not None:
                    requested.add(parsed)
        try:
            authorized = await self._vehicles(principal, requested)
        except Exception:
            logger.exception("Tracking WebSocket subscription failed.")
            authorized = set()
        self._subscribed = authorized
        self._last_sent = {}
        self._alert_cursor = self._clock()
        self._alert_after_id = None

    async def _push_changes(self, principal: Principal) -> bool:
        try:
            states = await self._states(principal, self._subscribed)
        except Exception:
            logger.exception("Tracking WebSocket state poll failed.")
            return True
        for vehicle_id, state in states.items():
            if vehicle_id not in self._subscribed:
                continue
            if self._last_sent.get(vehicle_id) == state:
                continue
            if not await self._send(state):
                return False
            self._last_sent[vehicle_id] = state
        for vehicle_id in list(self._last_sent):
            if vehicle_id not in states:
                self._last_sent.pop(vehicle_id, None)
        return await self._push_alerts(principal)

    async def _push_alerts(self, principal: Principal) -> bool:
        if self._alert_cursor is None:
            return True
        try:
            events = await self._alerts(
                principal, self._subscribed, self._alert_cursor, self._alert_after_id
            )
        except Exception:
            logger.exception("Tracking WebSocket alert poll failed.")
            return True
        for event in events:
            if not await self._send(event.payload):
                return False
            # Keyset cursor: the next poll continues after (created_at, id),
            # so alerts beyond the per-poll limit are sent on later polls.
            self._alert_cursor = event.created_at
            self._alert_after_id = event.alert_id
        return True


@router.websocket("/ws/tracking")
async def tracking_websocket(websocket: WebSocket) -> None:
    settings = get_settings()
    handler = TrackingSocket(
        websocket,
        auth_timeout=settings.tracking_ws_auth_timeout_seconds,
        poll_interval=settings.tracking_ws_poll_seconds,
        revalidate_interval=settings.tracking_ws_revalidate_seconds,
    )
    await handler.run()
