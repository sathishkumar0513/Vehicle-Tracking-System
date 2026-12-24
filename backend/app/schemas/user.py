"""Company user, membership and role schemas."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class UserInviteRequest(BaseModel):
    email: EmailStr
    role: str = Field(min_length=2, max_length=50)
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    password: str | None = Field(default=None, min_length=10, max_length=128)
    phone: str | None = Field(default=None, max_length=40)


class UserUpdateRequest(BaseModel):
    role: str | None = Field(default=None, min_length=2, max_length=50)
    status: str | None = Field(default=None, pattern=r"^(active|suspended)$")
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = Field(default=None, max_length=40)


class CompanyUserRead(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    phone: str | None
    is_active: bool
    membership_id: uuid.UUID
    role: str
    status: str
    joined_at: datetime | None
    last_login_at: datetime | None


class RoleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    name: str
    description: str | None
    permissions: list[str]
