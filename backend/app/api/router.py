"""API v1 router aggregation."""

from fastapi import APIRouter

from app.api import auth, companies, devices, health, roles, users, vehicles

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(companies.router)
api_router.include_router(users.router)
api_router.include_router(roles.router)
api_router.include_router(vehicles.router)
api_router.include_router(devices.router)
