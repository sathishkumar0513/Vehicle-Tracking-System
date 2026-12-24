"""Pure mapping and validation between Traccar payloads and SAJO data."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

KNOTS_TO_KMH = 1.852
DEFAULT_FUTURE_SKEW_SECONDS = 300
_IMEI_RE = re.compile(r"^[0-9]{15}$")
_MAX_ATTRIBUTE_KEYS = 64
_MAX_ATTRIBUTE_KEY_LENGTH = 64
_MAX_ATTRIBUTE_STRING_LENGTH = 200


class TraccarMappingError(ValueError):
    """Traccar returned data that SAJO cannot map."""


class InvalidPositionError(ValueError):
    """A Traccar position failed validation and must not be stored."""


@dataclass(frozen=True)
class TraccarDevice:
    id: int
    unique_id: str
    name: str | None = None
    status: str | None = None
    last_update: datetime | None = None


@dataclass(frozen=True)
class MappedPosition:
    traccar_position_id: int
    traccar_device_id: int | None
    imei: str | None
    fix_time: datetime
    latitude: float
    longitude: float
    speed_kmh: float | None
    course: float | None
    altitude: float | None
    accuracy: float | None
    ignition: bool | None
    motion: bool | None
    battery_voltage: float | None
    external_power: bool | None
    attributes: dict[str, Any]


def _is_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _as_float(value: Any) -> float | None:
    return float(value) if _is_number(value) else None


def _as_bool(value: Any) -> bool | None:
    # Only real booleans are trusted. 0/1 or strings are not converted.
    return value if isinstance(value, bool) else None


def _parse_iso_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _clean_attributes(raw: Any) -> dict[str, Any]:
    """Keep a bounded set of scalar protocol attributes; drop nested values."""
    if not isinstance(raw, dict):
        return {}
    cleaned: dict[str, Any] = {}
    for key, value in raw.items():
        if len(cleaned) >= _MAX_ATTRIBUTE_KEYS:
            break
        if not isinstance(key, str) or len(key) > _MAX_ATTRIBUTE_KEY_LENGTH:
            continue
        if isinstance(value, bool) or value is None:
            cleaned[key] = value
        elif isinstance(value, (int, float)) and math.isfinite(float(value)):
            cleaned[key] = value
        elif isinstance(value, str):
            cleaned[key] = value[:_MAX_ATTRIBUTE_STRING_LENGTH]
    return cleaned


def normalize_imei_candidate(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    return cleaned if _IMEI_RE.fullmatch(cleaned) else None


def map_traccar_device(payload: Any) -> TraccarDevice:
    if not isinstance(payload, dict):
        raise TraccarMappingError("Traccar device must be an object.")
    device_id = payload.get("id")
    unique_id = payload.get("uniqueId")
    if not isinstance(device_id, int) or isinstance(device_id, bool) or device_id <= 0:
        raise TraccarMappingError("Traccar device id is missing or invalid.")
    if not isinstance(unique_id, str) or not unique_id.strip():
        raise TraccarMappingError("Traccar device uniqueId is missing.")
    name = payload.get("name")
    status = payload.get("status")
    return TraccarDevice(
        id=device_id,
        unique_id=unique_id.strip(),
        name=name.strip() if isinstance(name, str) and name.strip() else None,
        status=status if isinstance(status, str) and status.strip() else None,
        last_update=_parse_iso_datetime(payload.get("lastUpdate")),
    )


def map_traccar_position(
    payload: Any,
    *,
    now: datetime | None = None,
    future_skew_seconds: int = DEFAULT_FUTURE_SKEW_SECONDS,
) -> MappedPosition:
    if not isinstance(payload, dict):
        raise InvalidPositionError("Position must be an object.")

    position_id = payload.get("id")
    if not isinstance(position_id, int) or isinstance(position_id, bool) or position_id <= 0:
        raise InvalidPositionError("Position id is missing or invalid.")

    raw_latitude = payload.get("latitude")
    raw_longitude = payload.get("longitude")
    if not _is_number(raw_latitude) or not _is_number(raw_longitude):
        raise InvalidPositionError("Latitude and longitude must be numbers.")
    latitude = float(raw_latitude)
    longitude = float(raw_longitude)
    if latitude < -90.0 or latitude > 90.0:
        raise InvalidPositionError("Latitude is out of range.")
    if longitude < -180.0 or longitude > 180.0:
        raise InvalidPositionError("Longitude is out of range.")

    fix_time = _parse_iso_datetime(payload.get("fixTime"))
    if fix_time is None:
        raise InvalidPositionError("fixTime is missing or invalid.")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    if fix_time > current + timedelta(seconds=future_skew_seconds):
        raise InvalidPositionError("fixTime is too far in the future.")

    raw_device_id = payload.get("deviceId")
    traccar_device_id = (
        raw_device_id
        if isinstance(raw_device_id, int) and not isinstance(raw_device_id, bool) and raw_device_id > 0
        else None
    )
    imei: str | None = None
    for key in ("uniqueId", "deviceUniqueId", "imei"):
        candidate = normalize_imei_candidate(payload.get(key))
        if candidate is not None:
            imei = candidate
            break

    raw_speed = _as_float(payload.get("speed"))
    speed_kmh = (
        round(raw_speed * KNOTS_TO_KMH, 2) if raw_speed is not None and raw_speed >= 0 else None
    )
    raw_course = _as_float(payload.get("course"))
    course = round(raw_course, 2) if raw_course is not None and 0.0 <= raw_course < 360.0 else None
    altitude = _as_float(payload.get("altitude"))
    raw_accuracy = _as_float(payload.get("accuracy"))
    accuracy = raw_accuracy if raw_accuracy is not None and raw_accuracy >= 0 else None

    attributes = _clean_attributes(payload.get("attributes"))
    raw_battery = _as_float(attributes.get("batteryVoltage"))
    battery_voltage = raw_battery if raw_battery is not None and raw_battery >= 0 else None

    return MappedPosition(
        traccar_position_id=position_id,
        traccar_device_id=traccar_device_id,
        imei=imei,
        fix_time=fix_time,
        latitude=latitude,
        longitude=longitude,
        speed_kmh=speed_kmh,
        course=course,
        altitude=altitude,
        accuracy=accuracy,
        ignition=_as_bool(attributes.get("ignition")),
        motion=_as_bool(attributes.get("motion")),
        battery_voltage=battery_voltage,
        external_power=_as_bool(attributes.get("power")),
        attributes=attributes,
    )
