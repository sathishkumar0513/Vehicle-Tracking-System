"""Model exports. Importing this package registers all tables on Base.metadata."""

from app.models.audit import AuditLog, LoginHistory, SecurityEvent
from app.models.base import Base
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

__all__ = [
    "AuditLog",
    "Base",
    "Company",
    "CompanySetting",
    "DeviceAssignment",
    "DeviceHealth",
    "GpsDevice",
    "LoginHistory",
    "Membership",
    "Permission",
    "RefreshToken",
    "Role",
    "RolePermission",
    "SecurityEvent",
    "User",
    "Vehicle",
    "VehicleCategory",
]
