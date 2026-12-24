"""Password hashing, JWT access tokens and refresh token helpers."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import Settings

# Argon2id is the default for argon2-cffi's PasswordHasher.
_hasher = PasswordHasher()


class TokenError(Exception):
    """Raised when an access token is invalid or expired."""


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def create_access_token(
    settings: Settings,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID | None,
    membership_id: uuid.UUID | None,
    role: str | None,
    is_platform_admin: bool,
    now: datetime | None = None,
) -> tuple[str, int]:
    """Return (token, expires_in_seconds)."""
    issued_at = now or datetime.now(timezone.utc)
    expires_in = settings.jwt_access_token_minutes * 60
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "tid": str(tenant_id) if tenant_id else None,
        "mid": str(membership_id) if membership_id else None,
        "role": role,
        "pa": is_platform_admin,
        "type": "access",
        "iat": int(issued_at.timestamp()),
        "exp": int((issued_at + timedelta(seconds=expires_in)).timestamp()),
    }
    token = jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return token, expires_in


def decode_access_token(settings: Settings, token: str) -> dict[str, Any]:
    if not settings.jwt_secret_key:
        raise TokenError("JWT signing key is not configured.")
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["exp", "iat", "sub", "type"]},
        )
    except jwt.PyJWTError as exc:
        raise TokenError(str(exc)) from exc
    if payload.get("type") != "access":
        raise TokenError("Wrong token type.")
    try:
        uuid.UUID(str(payload["sub"]))
    except (ValueError, KeyError) as exc:
        raise TokenError("Invalid subject.") from exc
    return payload


def generate_refresh_token(user_id: uuid.UUID) -> tuple[str, str]:
    """Return (raw_token, sha256_hex_hash). Raw format: '<user_id>.<secret>'."""
    raw = f"{user_id}.{secrets.token_urlsafe(48)}"
    return raw, hash_refresh_token(raw)


def hash_refresh_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def parse_refresh_token_user_id(raw_token: str) -> uuid.UUID | None:
    """Extract the user ID prefix so RLS context can be set before lookup."""
    prefix = raw_token.split(".", 1)[0]
    try:
        return uuid.UUID(prefix)
    except (ValueError, AttributeError):
        return None
