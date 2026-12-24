"""Traccar device operations: create, lookup by IMEI (uniqueId), list."""

from __future__ import annotations

from app.integrations.traccar.traccar_client import TraccarAPIError, TraccarClient
from app.integrations.traccar.traccar_mappers import (
    TraccarDevice,
    TraccarMappingError,
    map_traccar_device,
)

DEVICES_PATH = "/api/devices"


async def create_device(client: TraccarClient, *, imei: str, name: str) -> TraccarDevice:
    data = await client.post_json(DEVICES_PATH, json={"name": name, "uniqueId": imei})
    return map_traccar_device(data)


async def list_devices(client: TraccarClient) -> list[TraccarDevice]:
    data = await client.get_json(DEVICES_PATH)
    if not isinstance(data, list):
        raise TraccarMappingError("Traccar devices response must be a list.")
    return [map_traccar_device(item) for item in data]


async def find_device_by_imei(client: TraccarClient, imei: str) -> TraccarDevice | None:
    for device in await list_devices(client):
        if device.unique_id == imei:
            return device
    return None


def _is_duplicate_error(exc: TraccarAPIError) -> bool:
    return exc.status_code == 409 or (
        exc.status_code == 400 and "unique" in exc.message.lower()
    )


async def ensure_device(client: TraccarClient, *, imei: str, name: str) -> TraccarDevice:
    """Create the Traccar device, or link an existing one with the same IMEI.

    Linking an existing Traccar device makes registration recoverable after a
    partial failure (Traccar created the device but the SAJO transaction failed).
    """
    try:
        return await create_device(client, imei=imei, name=name)
    except TraccarAPIError as exc:
        if not _is_duplicate_error(exc):
            raise
        existing = await find_device_by_imei(client, imei)
        if existing is None:
            raise
        return existing
