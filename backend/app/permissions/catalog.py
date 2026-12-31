"""Role and permission catalog (Phase 1).

The same values are seeded by migration 0001. Keep both in sync; tests check
that the seeded catalog matches this module.
"""

from __future__ import annotations

ROLE_SUPER_ADMIN = "super_admin"
ROLE_COMPANY_ADMIN = "company_admin"
ROLE_FLEET_MANAGER = "fleet_manager"
ROLE_DISPATCHER = "dispatcher"
ROLE_VIEWER = "viewer"

# Roles a company admin may assign inside their own company.
TENANT_ROLE_CODES = (
    ROLE_COMPANY_ADMIN,
    ROLE_FLEET_MANAGER,
    ROLE_DISPATCHER,
    ROLE_VIEWER,
)

ROLE_DEFINITIONS: dict[str, tuple[str, str]] = {
    ROLE_SUPER_ADMIN: ("SAJO Super Admin", "Platform administration. No tenant data access by default."),
    ROLE_COMPANY_ADMIN: ("Company Admin", "Full control inside the company."),
    ROLE_FLEET_MANAGER: ("Fleet Manager", "Manage vehicles, drivers, trips, alerts and reports."),
    ROLE_DISPATCHER: ("Dispatcher", "Monitor live vehicles and manage permitted trip operations."),
    ROLE_VIEWER: ("Viewer", "Read-only access to company data."),
}

# (code, resource, action, description)
PERMISSION_DEFINITIONS: list[tuple[str, str, str, str]] = [
    ("company.read", "company", "read", "View company profile and settings"),
    ("company.manage", "company", "manage", "Update company profile and settings"),
    ("users.read", "users", "read", "View company users"),
    ("users.invite", "users", "invite", "Invite or add users to the company"),
    ("users.update", "users", "update", "Update company users and roles"),
    ("users.remove", "users", "remove", "Remove users from the company"),
    ("roles.read", "roles", "read", "View roles and permissions"),
    ("vehicles.read", "vehicles", "read", "View vehicles"),
    ("vehicles.manage", "vehicles", "manage", "Create, update and archive vehicles"),
    ("devices.read", "devices", "read", "View GPS devices"),
    ("devices.manage", "devices", "manage", "Register and update GPS devices"),
    ("devices.assign", "devices", "assign", "Assign and unassign GPS devices"),
    ("cctv.read", "cctv", "read", "View vehicle CCTV cameras, live streams and recordings"),
    ("cctv.manage", "cctv", "manage", "Manage vehicle CCTV cameras and recordings"),
    ("drivers.read", "drivers", "read", "View drivers"),
    ("drivers.manage", "drivers", "manage", "Create, update and archive drivers"),
    ("drivers.assign", "drivers", "assign", "Assign and unassign drivers to vehicles"),
    ("trips.read", "trips", "read", "View trips"),
    ("trips.manage", "trips", "manage", "Manage trip operations"),
    ("tracking.read", "tracking", "read", "View live and historical tracking"),
    ("geofences.read", "geofences", "read", "View geofences"),
    ("geofences.manage", "geofences", "manage", "Create, update and delete geofences"),
    ("alerts.read", "alerts", "read", "View alerts and rules"),
    ("alerts.manage", "alerts", "manage", "Acknowledge alerts and manage rules"),
    ("reports.read", "reports", "read", "View reports"),
    ("reports.export", "reports", "export", "Export reports"),
    ("subscription.read", "subscription", "read", "View subscription and invoices"),
    ("subscription.manage", "subscription", "manage", "Manage subscription"),
    ("audit.read", "audit", "read", "View audit logs"),
    ("platform.companies.read", "platform.companies", "read", "List and view all companies"),
    ("platform.companies.create", "platform.companies", "create", "Create companies"),
    ("platform.companies.manage", "platform.companies", "manage", "Activate and deactivate companies"),
    ("platform.health.read", "platform.health", "read", "View platform health"),
]

PLATFORM_PERMISSION_CODES = tuple(
    code for code, _resource, _action, _desc in PERMISSION_DEFINITIONS if code.startswith("platform.")
)

ROLE_PERMISSION_CODES: dict[str, tuple[str, ...]] = {
    ROLE_SUPER_ADMIN: PLATFORM_PERMISSION_CODES,
    ROLE_COMPANY_ADMIN: (
        "company.read",
        "company.manage",
        "users.read",
        "users.invite",
        "users.update",
        "users.remove",
        "roles.read",
        "vehicles.read",
        "vehicles.manage",
        "devices.read",
        "devices.manage",
        "devices.assign",
        "cctv.read",
        "cctv.manage",
        "drivers.read",
        "drivers.manage",
        "drivers.assign",
        "trips.read",
        "trips.manage",
        "tracking.read",
        "geofences.read",
        "geofences.manage",
        "alerts.read",
        "alerts.manage",
        "reports.read",
        "reports.export",
        "subscription.read",
        "subscription.manage",
        "audit.read",
    ),
    ROLE_FLEET_MANAGER: (
        "vehicles.read",
        "vehicles.manage",
        "devices.read",
        "cctv.read",
        "cctv.manage",
        "drivers.read",
        "drivers.manage",
        "drivers.assign",
        "trips.read",
        "trips.manage",
        "tracking.read",
        "geofences.read",
        "geofences.manage",
        "alerts.read",
        "alerts.manage",
        "reports.read",
        "reports.export",
    ),
    ROLE_DISPATCHER: (
        "vehicles.read",
        "cctv.read",
        "drivers.read",
        "trips.read",
        "trips.manage",
        "tracking.read",
        "geofences.read",
        "alerts.read",
    ),
    ROLE_VIEWER: (
        "vehicles.read",
        "cctv.read",
        "trips.read",
        "tracking.read",
        "alerts.read",
        "reports.read",
    ),
}
