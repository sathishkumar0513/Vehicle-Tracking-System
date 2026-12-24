"""Mock Traccar HTTP transport and helpers for tests (no real network)."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx

from app.api import deps as api_deps
from app.integrations.traccar.traccar_client import TraccarClient


def session_ok(cookie: str = "JSESSIONID=test-session") -> httpx.Response:
    return httpx.Response(
        200,
        json={"id": 1, "email": "api@traccar.local"},
        headers={"Set-Cookie": f"{cookie}; Path=/; HttpOnly"},
    )


def device_json(device_id: int, imei: str, name: str | None = None) -> dict[str, Any]:
    return {
        "id": device_id,
        "name": name or f"SAJO {imei}",
        "uniqueId": imei,
        "status": "offline",
        "lastUpdate": "2026-12-24T11:59:00Z",
    }


def request_json(request: httpx.Request) -> Any:
    return json.loads(request.content)


class MockTraccar:
    """In-process Traccar double backed by httpx.MockTransport."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []
        self.handler: Callable[[httpx.Request], httpx.Response] | None = None

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.handler is None:
            raise AssertionError(f"Unexpected Traccar request: {request.method} {request.url}")
        return self.handler(request)

    async def _sleep(self, delay: float) -> None:
        self.sleeps.append(delay)

    def client(
        self,
        *,
        max_retries: int = 0,
        backoff_base: float = 0.5,
        email: str = "api@traccar.local",
        password: str = "traccar-secret",
    ) -> TraccarClient:
        return TraccarClient(
            base_url="http://traccar.local",
            email=email,
            password=password,
            timeout=1.0,
            max_retries=max_retries,
            backoff_base=backoff_base,
            transport=httpx.MockTransport(self._handle),
            sleep=self._sleep,
        )

    def calls(self) -> list[str]:
        return [f"{request.method} {request.url.path}" for request in self.requests]


def use_traccar(traccar_client: Any) -> None:
    """Override the API Traccar dependency for the current test."""
    from app.main import app

    app.dependency_overrides[api_deps.get_traccar_client_dep] = lambda: traccar_client
