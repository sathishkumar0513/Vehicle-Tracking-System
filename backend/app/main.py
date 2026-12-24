"""SAJO VTS API entry point."""

from __future__ import annotations

import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import tracking_ws
from app.api.router import api_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers


def _check_production_secrets(settings: Settings) -> None:
    if settings.app_env != "production":
        return
    if len(settings.jwt_secret_key) < 32 or "change-me" in settings.jwt_secret_key:
        raise RuntimeError("JWT_SECRET_KEY must be a strong random value in production.")
    if not settings.traccar_admin_email or "change-me" in settings.traccar_admin_password:
        raise RuntimeError("Traccar admin credentials must be configured in production.")
    if not settings.traccar_enabled:
        raise RuntimeError("TRACCAR_ENABLED must be true in production.")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    _check_production_secrets(settings)

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url="/docs" if settings.app_env != "production" else None,
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request.state.request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)
    app.include_router(tracking_ws.router)

    @app.get("/health", include_in_schema=False)
    async def root_health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
