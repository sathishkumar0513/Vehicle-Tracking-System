"""Model exports. Importing this package registers all tables on Base.metadata."""

from app.models.alerts import Alert, AlertRule, Notification, NotificationDeliveryLog
from app.models.audit import AuditLog, LoginHistory, SecurityEvent
from app.models.base import Base
from app.models.cctv import CctvCamera, CctvRecording
from app.models.fleet import (
    DeviceAssignment,
    DeviceHealth,
    GpsDevice,
    Vehicle,
    VehicleCategory,
)
from app.models.identity import (
    Company,
    CompanySetting,
    Membership,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    User,
)
from app.models.tracking import CurrentPosition, Position
from app.models.trips import Trip, TripEvent, TripPoint

__all__ = [
    "Alert",
    "AlertRule",
    "AuditLog",
    "Base",
    "CctvCamera",
    "CctvRecording",
    "Company",
    "CompanySetting",
    "CurrentPosition",
    "DeviceAssignment",
    "DeviceHealth",
    "GpsDevice",
    "LoginHistory",
    "Membership",
    "Notification",
    "NotificationDeliveryLog",
    "Permission",
    "Position",
    "RefreshToken",
    "Role",
    "RolePermission",
    "SecurityEvent",
    "Trip",
    "TripEvent",
    "TripPoint",
    "User",
    "Vehicle",
    "VehicleCategory",
]
