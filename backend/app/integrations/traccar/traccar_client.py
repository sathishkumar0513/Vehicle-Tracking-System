"""Traccar HTTP client.

Server-side only. Handles session login, timeouts, bounded retries with
exponential backoff, and error mapping. Credentials are sent only to the
Traccar session endpoint and are never logged or returned in errors.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.core.config import get_settings


class TraccarError(Exception):
    """Base error for Traccar integration failures."""


class TraccarAuthError(TraccarError):
    """Traccar rejected the configured API credentials."""


class TraccarConnectionError(TraccarError):
    """Traccar could not be reached or kept failing at the transport level."""


class TraccarAPIError(TraccarError):
    """Traccar returned an error HTTP status."""

    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        self.message = message
        super().__init__(f"Traccar API error {status_code}: {message}")


class TraccarConflictError(TraccarAPIError):
    """Traccar reported a conflict (for example a duplicate uniqueId)."""


def _safe_message(response: httpx.Response) -> str:
    text = (response.text or "").strip().replace("\r", " ").replace("\n", " ")
    return text[:200] or response.reason_phrase or "request failed"


class TraccarClient:
    def __init__(
        self,
        *,
        base_url: str,
        email: str,
        password: str,
        timeout: float = 10.0,
        max_retries: int = 3,
        backoff_base: float = 0.5,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Callable[[float], Awaitable[None]] | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._email = email
        self._password = password
        self._max_retries = max(0, max_retries)
        self._backoff_base = max(0.0, backoff_base)
        self._sleep = sleep or asyncio.sleep
        self._client = httpx.AsyncClient(
            base_url=self._base_url, timeout=timeout, transport=transport
        )
        self._authenticated = False
        self._auth_lock = asyncio.Lock()

    async def close(self) -> None:
        await self._client.aclose()

    async def _authenticate(self) -> None:
        async with self._auth_lock:
            if self._authenticated:
                return
            for attempt in range(self._max_retries + 1):
                try:
                    response = await self._client.post(
                        "/api/session",
                        params={"email": self._email, "password": self._password},
                    )
                except httpx.HTTPError as exc:
                    if attempt >= self._max_retries:
                        raise TraccarConnectionError("Cannot reach Traccar.") from exc
                    await self._sleep(self._backoff_base * (2**attempt))
                    continue
                if response.status_code in (401, 403):
                    raise TraccarAuthError("Traccar rejected the configured credentials.")
                if response.status_code >= 500 and attempt < self._max_retries:
                    await self._sleep(self._backoff_base * (2**attempt))
                    continue
                if response.status_code >= 400:
                    raise TraccarAPIError(response.status_code, _safe_message(response))
                self._authenticated = True
                return

    async def request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        await self._authenticate()
        auth_retried = False
        failed_attempts = 0
        while True:
            try:
                response = await self._client.request(method, path, **kwargs)
            except httpx.HTTPError as exc:
                if failed_attempts >= self._max_retries:
                    raise TraccarConnectionError("Cannot reach Traccar.") from exc
            else:
                if response.status_code in (401, 403):
                    # One session refresh; it does not use the retry budget.
                    if auth_retried:
                        raise TraccarAuthError("Traccar rejected the configured credentials.")
                    auth_retried = True
                    self._authenticated = False
                    await self._authenticate()
                    continue
                if response.status_code >= 500:
                    if failed_attempts >= self._max_retries:
                        raise TraccarAPIError(response.status_code, _safe_message(response))
                elif response.status_code == 409:
                    raise TraccarConflictError(409, _safe_message(response))
                elif response.status_code >= 400:
                    raise TraccarAPIError(response.status_code, _safe_message(response))
                else:
                    return response
            await self._sleep(self._backoff_base * (2**failed_attempts))
            failed_attempts += 1

    @staticmethod
    def _json(response: httpx.Response) -> Any:
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise TraccarError("Traccar returned an invalid JSON response.") from exc

    async def get_json(self, path: str, **kwargs: Any) -> Any:
        return self._json(await self.request("GET", path, **kwargs))

    async def post_json(self, path: str, **kwargs: Any) -> Any:
        return self._json(await self.request("POST", path, **kwargs))

    async def put_json(self, path: str, **kwargs: Any) -> Any:
        return self._json(await self.request("PUT", path, **kwargs))

    async def websocket_cookie(self) -> str | None:
        """Return the authenticated session cookie header for the WebSocket handshake."""
        await self._authenticate()
        if not self._client.cookies:
            return None
        return "; ".join(f"{name}={value}" for name, value in self._client.cookies.items())


_shared_client: TraccarClient | None = None


def get_shared_client() -> TraccarClient:
    global _shared_client
    if _shared_client is None:
        settings = get_settings()
        _shared_client = TraccarClient(
            base_url=settings.traccar_base_url,
            email=settings.traccar_admin_email,
            password=settings.traccar_admin_password,
            timeout=settings.traccar_api_timeout_seconds,
            max_retries=settings.traccar_client_retries,
            backoff_base=settings.traccar_client_backoff_seconds,
        )
    return _shared_client


async def close_shared_client() -> None:
    global _shared_client
    if _shared_client is not None:
        await _shared_client.close()
        _shared_client = None
