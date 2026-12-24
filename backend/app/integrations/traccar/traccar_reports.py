"""Traccar report queries (reconciliation only, not the primary trip store)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.integrations.traccar.traccar_client import TraccarClient
from app.integrations.traccar.traccar_mappers import TraccarMappingError

TRIPS_PATH = "/api/reports/trips"


async def fetch_trips(
    client: TraccarClient,
    *,
    device_id: int,
    from_time: datetime,
    to_time: datetime,
) -> list[dict[str, Any]]:
    params = {
        "deviceId": str(device_id),
        "from": from_time.astimezone(timezone.utc).isoformat(),
        "to": to_time.astimezone(timezone.utc).isoformat(),
    }
    data = await client.get_json(TRIPS_PATH, params=params)
    if not isinstance(data, list):
        raise TraccarMappingError("Traccar trips report response must be a list.")
    return data
