"""Traccar position queries (latest and historical)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.integrations.traccar.traccar_client import TraccarClient
from app.integrations.traccar.traccar_mappers import TraccarMappingError

POSITIONS_PATH = "/api/positions"


async def fetch_positions(
    client: TraccarClient,
    *,
    device_id: int | None = None,
    from_time: datetime | None = None,
    to_time: datetime | None = None,
) -> list[dict[str, Any]]:
    params: dict[str, str] = {}
    if device_id is not None:
        params["deviceId"] = str(device_id)
    if from_time is not None:
        params["from"] = from_time.astimezone(timezone.utc).isoformat()
    if to_time is not None:
        params["to"] = to_time.astimezone(timezone.utc).isoformat()
    data = await client.get_json(POSITIONS_PATH, params=params)
    if not isinstance(data, list):
        raise TraccarMappingError("Traccar positions response must be a list.")
    return data
