"""CCTV live stream relay client (MediaMTX) and signed live link tokens.

The relay pulls camera streams and republishes them as HLS on the internal
relay server. Browsers never get the relay server address or the camera URL.
They get a short-lived signed backend URL. The backend proxy checks the token,
the user and the camera before it forwards each playlist or segment request.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import uuid
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from app.core.config import get_settings

PATH_PREFIX = "cctv"
_RESOURCE_SEGMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
_QUERY_PATTERN = re.compile(r"^[A-Za-z0-9_=&.%+-]{0,300}$")
_MAX_RESOURCE_DEPTH = 3


class RelayError(RuntimeError):
    """The stream relay could not accept or reach the camera."""


class LiveTokenError(Exception):
    """The live link token is missing, invalid or expired."""


@dataclass(frozen=True)
class LiveTokenClaims:
    camera_id: uuid.UUID
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    expires_at: int


def has_credentials(url: str) -> bool:
    """True when the URL contains user info (for example a password)."""
    try:
        return "@" in urlsplit(url).netloc
    except ValueError:
        return False


def requires_relay(protocol: str, url: str) -> bool:
    """RTSP cannot play in a browser. URLs with credentials must stay server side."""
    return protocol == "rtsp" or has_credentials(url)


def relay_path_name(camera_id: uuid.UUID) -> str:
    """Opaque relay path name. It contains no tenant data or camera credentials."""
    return f"{PATH_PREFIX}-{camera_id.hex}"


def _urlsafe_b64encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _urlsafe_b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _signing_key() -> bytes:
    secret = get_settings().jwt_secret_key
    if not secret:
        raise RelayError("Live stream link signing is not configured.")
    return secret.encode("utf-8")


def _sign(body: str) -> str:
    digest = hmac.new(_signing_key(), body.encode("ascii"), hashlib.sha256).digest()
    return _urlsafe_b64encode(digest)


def create_live_token(
    *,
    camera_id: uuid.UUID,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    ttl_seconds: int | None = None,
) -> str:
    """Create a short-lived signed token for one user and one camera."""
    settings = get_settings()
    ttl = settings.cctv_live_token_ttl_seconds if ttl_seconds is None else ttl_seconds
    payload = json.dumps(
        {
            "cid": camera_id.hex,
            "tid": tenant_id.hex,
            "uid": user_id.hex,
            "exp": int(time.time()) + int(ttl),
        },
        separators=(",", ":"),
    ).encode("utf-8")
    body = _urlsafe_b64encode(payload)
    return f"{body}.{_sign(body)}"


def verify_live_token(token: str) -> LiveTokenClaims:
    """Validate the token signature and expiry. Raise LiveTokenError when bad."""
    if token.count(".") != 1:
        raise LiveTokenError("Invalid live link.")
    body, signature = token.split(".", 1)
    try:
        expected = _sign(body)
    except (RelayError, UnicodeEncodeError):
        raise LiveTokenError("Live links are not configured.") from None
    if not hmac.compare_digest(signature, expected):
        raise LiveTokenError("Invalid live link.")
    try:
        data = json.loads(_urlsafe_b64decode(body))
        claims = LiveTokenClaims(
            camera_id=uuid.UUID(str(data["cid"])),
            tenant_id=uuid.UUID(str(data["tid"])),
            user_id=uuid.UUID(str(data["uid"])),
            expires_at=int(data["exp"]),
        )
    except (ValueError, KeyError, TypeError):
        raise LiveTokenError("Invalid live link.") from None
    if time.time() >= claims.expires_at:
        raise LiveTokenError("The live link has expired.")
    return claims


def live_proxy_url(token: str) -> str:
    """Backend URL for the HLS playlist. Segment URLs resolve under the same prefix."""
    prefix = get_settings().api_v1_prefix.rstrip("/")
    return f"{prefix}/cctv/relay/{token}/index.m3u8"


def is_valid_resource(resource: str) -> bool:
    if not resource or len(resource) > 200:
        return False
    segments = resource.split("/")
    if len(segments) > _MAX_RESOURCE_DEPTH:
        return False
    return all(_RESOURCE_SEGMENT.fullmatch(segment) is not None for segment in segments)


def is_valid_query(query: str) -> bool:
    return _QUERY_PATTERN.fullmatch(query) is not None


async def ensure_relay_path(camera_id: uuid.UUID, source_url: str) -> None:
    """Create or update the relay path for a camera.

    The path is on demand: the relay connects to the camera only while a viewer
    is watching.
    """
    settings = get_settings()
    api = settings.cctv_relay_api_url.rstrip("/")
    name = relay_path_name(camera_id)
    payload: dict[str, object] = {
        "source": source_url,
        "sourceOnDemand": True,
        "sourceOnDemandCloseAfter": "10s",
    }
    if source_url.lower().startswith("rtsp://"):
        payload["rtspTransport"] = "tcp"
    try:
        async with httpx.AsyncClient(timeout=settings.cctv_relay_timeout_seconds) as client:
            response = await client.post(f"{api}/v3/config/paths/add/{name}", json=payload)
            if response.status_code >= 400 and "exist" in response.text.lower():
                response = await client.patch(
                    f"{api}/v3/config/paths/patch/{name}", json=payload
                )
    except httpx.HTTPError as exc:
        raise RelayError("The live stream relay is not reachable.") from exc
    if response.status_code >= 400:
        raise RelayError("The live stream relay rejected the camera.")


async def remove_relay_path(camera_id: uuid.UUID) -> None:
    """Remove the relay path. Best-effort: the camera change must still succeed."""
    settings = get_settings()
    api = settings.cctv_relay_api_url.rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=settings.cctv_relay_timeout_seconds) as client:
            await client.delete(f"{api}/v3/config/paths/delete/{relay_path_name(camera_id)}")
    except httpx.HTTPError:
        pass


def _resource_media_type(resource: str) -> str:
    name = resource.rsplit("/", 1)[-1].lower()
    if name.endswith(".m3u8"):
        return "application/vnd.apple.mpegurl"
    if name.endswith(".ts"):
        return "video/mp2t"
    if name.endswith((".mp4", ".m4s")):
        return "video/mp4"
    if name.endswith(".aac"):
        return "audio/aac"
    return "application/octet-stream"


async def fetch_relay_resource(
    camera_id: uuid.UUID, resource: str, query: str
) -> tuple[int, str, bytes]:
    """Fetch one HLS playlist or segment from the internal relay server."""
    if not is_valid_resource(resource):
        raise RelayError("The stream resource is not valid.")
    settings = get_settings()
    base = settings.cctv_relay_hls_url.rstrip("/")
    url = f"{base}/{relay_path_name(camera_id)}/{resource}"
    if query:
        url = f"{url}?{query}"
    try:
        async with httpx.AsyncClient(timeout=settings.cctv_relay_timeout_seconds) as client:
            response = await client.get(url)
    except httpx.HTTPError as exc:
        raise RelayError("The live stream relay is not reachable.") from exc
    if response.status_code not in (200, 206):
        raise RelayError("The live stream is not ready. Check that the camera is online.")
    media_type = response.headers.get("content-type") or _resource_media_type(resource)
    return response.status_code, media_type, response.content
