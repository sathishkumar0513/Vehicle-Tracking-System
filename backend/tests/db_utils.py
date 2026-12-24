"""Direct database helpers for tests. Values come from env set by conftest."""

from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

import psycopg


def owner_dsn() -> str:
    return os.environ["DATABASE_URL_MIGRATIONS"].replace("postgresql+psycopg://", "postgresql://", 1)


def app_dsn() -> str:
    return os.environ["DATABASE_URL"].replace("postgresql+asyncpg://", "postgresql://", 1)


def fetch_all(sql: str, params: tuple[Any, ...] = ()) -> list[tuple[Any, ...]]:
    with psycopg.connect(owner_dsn()) as conn:
        return conn.execute(sql, params).fetchall()


def fetch_one(sql: str, params: tuple[Any, ...] = ()) -> tuple[Any, ...] | None:
    rows = fetch_all(sql, params)
    return rows[0] if rows else None


@contextmanager
def app_connection(
    *,
    tenant_id: uuid.UUID | str | None = None,
    user_id: uuid.UUID | str | None = None,
    platform_admin: bool = False,
    login_email: str | None = None,
) -> Iterator[psycopg.Connection]:
    """Connection as the restricted sajo_vts_app role with RLS context set.

    Always rolls back on exit so tests leave no data behind.
    """
    conn = psycopg.connect(app_dsn())
    try:
        conn.execute(
            "SELECT set_config('app.tenant_id', %s, true), "
            "set_config('app.user_id', %s, true), "
            "set_config('app.is_platform_admin', %s, true), "
            "set_config('app.login_email', %s, true)",
            (
                str(tenant_id) if tenant_id else "",
                str(user_id) if user_id else "",
                "on" if platform_admin else "off",
                login_email or "",
            ),
        )
        yield conn
    finally:
        conn.rollback()
        conn.close()
