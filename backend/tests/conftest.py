"""Pytest setup: points the app at the test database, migrates it, and cleans tables."""

from __future__ import annotations

import os
import uuid
from pathlib import Path

import psycopg
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings

BACKEND_DIR = Path(__file__).resolve().parents[1]
_base = Settings()

if not _base.test_database_url or not _base.test_database_url_migrations:
    raise RuntimeError(
        "TEST_DATABASE_URL and TEST_DATABASE_URL_MIGRATIONS are missing. "
        "Run deployment/scripts/setup_local_db.py first."
    )

# The app must run as sajo_vts_app against the test database. This must happen
# before app.core.db or app.main are imported by tests.
os.environ["DATABASE_URL"] = _base.test_database_url
os.environ["DATABASE_URL_MIGRATIONS"] = _base.test_database_url_migrations
os.environ["APP_ENV"] = "test"
os.environ["LOGIN_RATE_LIMIT_PER_MINUTE"] = "1000"
# Tests must never call a real Traccar server, even if the local .env enables it.
os.environ["TRACCAR_ENABLED"] = "false"
get_settings.cache_clear()

OWNER_DSN = _base.test_database_url_migrations.replace("postgresql+psycopg://", "postgresql://", 1)

TRUNCATE_TABLES = (
    "notification_delivery_logs, notifications, alerts, alert_rule_geofences, alert_rules, audit_logs, "
    "security_events, login_history, refresh_tokens, "
    "trip_events, trip_points, trips, current_positions, positions, "
    "cctv_recordings, cctv_cameras, "
    "device_health, device_assignments, gps_devices, vehicles, "
    "geofence_states, geofences, report_exports, report_schedules, "
    "company_settings, memberships, companies, users"
)


@pytest.fixture(scope="session", autouse=True)
def migrate_test_database():
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    cfg.set_main_option("sqlalchemy.url", _base.test_database_url_migrations)
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(autouse=True)
def clean_tables(migrate_test_database):
    """Run as the table owner (bypasses RLS) and empty all data tables per test."""
    with psycopg.connect(OWNER_DSN, autocommit=True) as conn:
        conn.execute(f"TRUNCATE TABLE {TRUNCATE_TABLES} CASCADE")
    from app.core.rate_limit import export_limiter, login_limiter

    export_limiter.reset()
    login_limiter.reset()
    yield


@pytest.fixture(autouse=True)
def clear_dependency_overrides():
    yield
    from app.main import app

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def client():
    from app.core.db import dispose_engine
    from app.main import app

    # Fresh engine per test avoids asyncpg connections crossing event loops.
    await dispose_engine()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as test_client:
        yield test_client
    await dispose_engine()


def insert_platform_admin(
    email: str = "platform@sajo.in",
    password: str = "PlatformPass123!",
    full_name: str = "Platform Admin",
) -> dict[str, str]:
    from app.core.security import hash_password

    user_id = uuid.uuid4()
    with psycopg.connect(OWNER_DSN, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO users (id, email, password_hash, full_name, is_active, is_platform_admin) "
            "VALUES (%s, %s, %s, %s, true, true)",
            (user_id, email.lower(), hash_password(password), full_name),
        )
    return {"id": str(user_id), "email": email, "password": password}


@pytest_asyncio.fixture
async def platform_admin(client) -> dict:
    info = insert_platform_admin()
    response = await client.post(
        "/api/v1/auth/login", json={"email": info["email"], "password": info["password"]}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    return {
        **info,
        "access_token": body["access_token"],
        "refresh_token": body["refresh_token"],
        "auth": body,
    }
