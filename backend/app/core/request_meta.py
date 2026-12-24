"""Per-request metadata used by auth and audit services."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request


@dataclass(frozen=True)
class RequestMeta:
    ip_address: str | None
    user_agent: str | None
    request_id: str | None


def get_request_meta(request: Request) -> RequestMeta:
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    if user_agent:
        user_agent = user_agent[:500]
    return RequestMeta(
        ip_address=client_ip[:64] if client_ip else None,
        user_agent=user_agent or None,
        request_id=getattr(request.state, "request_id", None),
    )
