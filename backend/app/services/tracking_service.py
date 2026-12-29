"""Tenant-scoped tracking reads: current positions, history and simplified route."""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import api_error
from app.repositories import fleet as fleet_repo
from app.repositories import tracking as repo
from app.schemas.common import Page
from app.schemas.tracking import (
    TRACKING_STATUSES,
    CurrentPositionRead,
    PositionRead,
    RoutePoint,
    RouteRead,
)

MAX_HISTORY_DAYS = 31
MAX_ROUTE_DAYS = 7
ROUTE_TOLERANCE_M = 10.0
_EARTH_RADIUS_M = 6_371_000.0


@dataclass(frozen=True)
class _RoutePoint:
    fix_time: datetime
    latitude: float
    longitude: float
    speed_kmh: float | None
    course: float | None
    ignition: bool | None


def _normalize_range(
    from_time: datetime, to_time: datetime, *, max_days: int
) -> tuple[datetime, datetime]:
    start = from_time if from_time.tzinfo is not None else from_time.replace(tzinfo=timezone.utc)
    end = to_time if to_time.tzinfo is not None else to_time.replace(tzinfo=timezone.utc)
    start = start.astimezone(timezone.utc)
    end = end.astimezone(timezone.utc)
    if end <= start:
        raise api_error(400, "invalid_time_range", "`to` must be later than `from`.")
    if end - start > timedelta(days=max_days):
        raise api_error(
            400,
            "invalid_time_range",
            f"The time range must not be longer than {max_days} days.",
        )
    return start, end


def _project_to_meters(points: list[_RoutePoint]) -> list[tuple[float, float]]:
    lat0 = points[0].latitude
    lon0 = points[0].longitude
    cos_lat0 = math.cos(math.radians(lat0))
    return [
        (
            math.radians(point.longitude - lon0) * cos_lat0 * _EARTH_RADIUS_M,
            math.radians(point.latitude - lat0) * _EARTH_RADIUS_M,
        )
        for point in points
    ]


def _segment_distance_sq(
    point: tuple[float, float],
    start: tuple[float, float],
    end: tuple[float, float],
) -> float:
    px, py = point
    ax, ay = start
    bx, by = end
    dx = bx - ax
    dy = by - ay
    length_sq = dx * dx + dy * dy
    if length_sq == 0.0:
        return (px - ax) ** 2 + (py - ay) ** 2
    t = ((px - ax) * dx + (py - ay) * dy) / length_sq
    t = max(0.0, min(1.0, t))
    cx = ax + t * dx
    cy = ay + t * dy
    return (px - cx) ** 2 + (py - cy) ** 2


def simplify_route(
    points: list[_RoutePoint], tolerance_m: float = ROUTE_TOLERANCE_M
) -> list[_RoutePoint]:
    """Douglas-Peucker simplification after removing consecutive duplicate fixes."""
    if not points:
        return []
    deduped = [points[0]]
    for point in points[1:]:
        last = deduped[-1]
        if point.latitude != last.latitude or point.longitude != last.longitude:
            deduped.append(point)
    if len(deduped) <= 2:
        return deduped

    projected = _project_to_meters(deduped)
    keep = [False] * len(deduped)
    keep[0] = True
    keep[-1] = True
    tolerance_sq = tolerance_m * tolerance_m
    stack = [(0, len(deduped) - 1)]
    while stack:
        start, end = stack.pop()
        farthest = -1
        farthest_sq = -1.0
        for index in range(start + 1, end):
            distance_sq = _segment_distance_sq(projected[index], projected[start], projected[end])
            if distance_sq > farthest_sq:
                farthest_sq = distance_sq
                farthest = index
        if farthest != -1 and farthest_sq > tolerance_sq:
            keep[farthest] = True
            stack.append((start, farthest))
            stack.append((farthest, end))
    return [point for point, flag in zip(deduped, keep) if flag]


def _to_position_read(position) -> PositionRead:
    return PositionRead(
        id=position.id,
        device_id=position.device_id,
        vehicle_id=position.vehicle_id,
        fix_time=position.fix_time,
        received_at=position.received_at,
        latitude=position.latitude,
        longitude=position.longitude,
        speed_kmh=position.speed,
        course=position.course,
        altitude=position.altitude,
        accuracy=position.accuracy,
        ignition=position.ignition,
        motion=position.motion,
        battery_voltage=position.battery_voltage,
        external_power=position.external_power,
        source=position.source,
    )


async def list_current(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID | None,
    status: str | None,
) -> list[CurrentPositionRead]:
    status_value: str | None = None
    if status is not None:
        status_value = status.strip().lower()
        if status_value not in TRACKING_STATUSES:
            raise api_error(
                400,
                "invalid_status",
                f"Status must be one of: {', '.join(TRACKING_STATUSES)}.",
            )
    if vehicle_id is not None and await fleet_repo.get_vehicle(session, vehicle_id, tenant_id=tenant_id) is None:
        raise api_error(404, "not_found", "Vehicle not found.")
    rows = await repo.list_current_positions(
        session, tenant_id=tenant_id, vehicle_id=vehicle_id, status=status_value
    )
    return [
        CurrentPositionRead(
            vehicle_id=vehicle.id,
            registration_number=vehicle.registration_number,
            category_code=category.code,
            device_id=current.device_id,
            fix_time=current.fix_time,
            latitude=current.latitude,
            longitude=current.longitude,
            speed_kmh=current.speed,
            course=current.course,
            ignition=current.ignition,
            motion=current.motion,
            status=current.status,
            last_received_at=current.last_received_at,
        )
        for current, vehicle, category in rows
    ]


async def list_history(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID | None,
    device_id: uuid.UUID | None,
    from_time: datetime,
    to_time: datetime,
    page: int,
    page_size: int,
) -> Page[PositionRead]:
    if vehicle_id is None and device_id is None:
        raise api_error(400, "scope_required", "Provide vehicle_id or device_id.")
    if vehicle_id is not None and await fleet_repo.get_vehicle(session, vehicle_id, tenant_id=tenant_id) is None:
        raise api_error(404, "not_found", "Vehicle not found.")
    if device_id is not None and await fleet_repo.get_device(session, device_id, tenant_id=tenant_id) is None:
        raise api_error(404, "not_found", "GPS device not found.")
    start, end = _normalize_range(from_time, to_time, max_days=MAX_HISTORY_DAYS)
    rows, total = await repo.list_position_history(
        session,
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        device_id=device_id,
        from_time=start,
        to_time=end,
        limit=page_size,
        offset=(page - 1) * page_size,
    )
    return Page(
        items=[_to_position_read(position) for position in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_route(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    vehicle_id: uuid.UUID,
    from_time: datetime,
    to_time: datetime,
) -> RouteRead:
    vehicle_row = await fleet_repo.get_vehicle_with_category(session, vehicle_id, tenant_id=tenant_id)
    if vehicle_row is None:
        raise api_error(404, "not_found", "Vehicle not found.")
    vehicle, _category = vehicle_row
    start, end = _normalize_range(from_time, to_time, max_days=MAX_ROUTE_DAYS)
    positions = await repo.list_positions_for_route(
        session,
        tenant_id=tenant_id,
        vehicle_id=vehicle_id,
        from_time=start,
        to_time=end,
    )
    raw_points = [
        _RoutePoint(
            fix_time=position.fix_time,
            latitude=position.latitude,
            longitude=position.longitude,
            speed_kmh=position.speed,
            course=position.course,
            ignition=position.ignition,
        )
        for position in positions
    ]
    simplified = simplify_route(raw_points)
    return RouteRead(
        vehicle_id=vehicle.id,
        registration_number=vehicle.registration_number,
        from_time=start,
        to_time=end,
        raw_point_count=len(raw_points),
        point_count=len(simplified),
        points=[
            RoutePoint(
                fix_time=point.fix_time,
                latitude=point.latitude,
                longitude=point.longitude,
                speed_kmh=point.speed_kmh,
                course=point.course,
                ignition=point.ignition,
            )
            for point in simplified
        ],
    )
