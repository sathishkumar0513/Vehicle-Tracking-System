"""Traccar message classification for WebSocket traffic.

Position messages are ingested now. Traccar event messages (ignition, alarm,
geofence, device online/offline) are classified here but are not processed
until alert handling is added in a later increment. Event report queries will
be added with that work, after verification against the deployed Traccar version.
"""

from __future__ import annotations

from typing import Any


def is_position_payload(data: Any) -> bool:
    """True when a decoded Traccar WebSocket message is a position."""
    return (
        isinstance(data, dict)
        and "latitude" in data
        and "longitude" in data
        and "fixTime" in data
    )


def extract_event_type(data: Any) -> str | None:
    """Return the Traccar event type for non-position messages, else None."""
    if not isinstance(data, dict) or is_position_payload(data):
        return None
    event_type = data.get("type")
    if isinstance(event_type, str) and event_type.strip():
        return event_type.strip()
    return None
