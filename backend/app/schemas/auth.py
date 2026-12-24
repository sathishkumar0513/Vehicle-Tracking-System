"""Auth request/response schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)
    company_id: uuid.UUID | None = None


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=512)


class LogoutRequest(BaseModel):
    refresh_token: str = Field(min_length=10, max_length=512)


class UserMe(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    full_name: str
    phone: str | None
    is_platform_admin: bool
    last_login_at: datetime | None


class MembershipSummary(BaseModel):
    company_id: uuid.UUID
    company_name: str
    company_code: str
    company_status: str
    membership_id: uuid.UUID
    role: str
    status: str


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserMe
    memberships: list[MembershipSummary]
    active_company_id: uuid.UUID | None
    permissions: list[str]


class MeResponse(BaseModel):
    user: UserMe
    memberships: list[MembershipSummary]
    active_company_id: uuid.UUID | None
    permissions: list[str]
