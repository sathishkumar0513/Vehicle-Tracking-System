"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api import (
    alerts,
    auth,
    cctv,
    companies,
    devices,
    drivers,
    geofences,
    health,
    reports,
    roles,
    tracking,
    trips,
    users,
    vehicles,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(companies.router)
api_router.include_router(users.router)
api_router.include_router(roles.router)
api_router.include_router(vehicles.router)
api_router.include_router(cctv.router)
api_router.include_router(drivers.router)
api_router.include_router(geofences.router)
api_router.include_router(reports.router)
api_router.include_router(devices.router)
api_router.include_router(tracking.router)
api_router.include_router(trips.router)
api_router.include_router(alerts.router)
