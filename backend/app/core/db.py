"""Database engine, sessions and tenant RLS context helpers."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_async_engine(
            get_settings().database_url,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
        )
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _session_factory


async def dispose_engine() -> None:
    """Dispose the engine and reset cached factory (used by tests/shutdown)."""
    global _engine, _session_factory
    if _engine is not None:
        await _engine.dispose()
    _engine = None
    _session_factory = None


async def get_db() -> AsyncIterator[AsyncSession]:
    """Request-scoped session. Commits on success, rolls back on error.

    The RLS context uses transaction-local settings (set_config(..., true)),
    so it is cleared automatically on commit/rollback before the connection
    returns to the pool.
    """
    async with get_session_factory()() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def apply_db_context(
    session: AsyncSession,
    *,
    tenant_id: uuid.UUID | str | None = None,
    user_id: uuid.UUID | str | None = None,
    is_platform_admin: bool = False,
    login_email: str | None = None,
) -> None:
    """Set all RLS context variables for the current transaction.

    Values not supplied are cleared. All four settings are always written so
    nothing leaks from an earlier statement in the same transaction.
    """
    await session.execute(
        text(
            "SELECT "
            "set_config('app.tenant_id', :tenant, true), "
            "set_config('app.user_id', :user_id, true), "
            "set_config('app.is_platform_admin', :platform_admin, true), "
            "set_config('app.login_email', :login_email, true)"
        ),
        {
            "tenant": str(tenant_id) if tenant_id else "",
            "user_id": str(user_id) if user_id else "",
            "platform_admin": "on" if is_platform_admin else "off",
            "login_email": login_email or "",
        },
    )
