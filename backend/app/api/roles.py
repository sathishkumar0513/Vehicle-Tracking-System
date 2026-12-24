"""Role and permission catalog routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Principal, get_principal
from app.core.db import get_db
from app.core.errors import api_error
from app.permissions.catalog import ROLE_SUPER_ADMIN
from app.repositories import identity as repo
from app.schemas.user import RoleRead

router = APIRouter(prefix="/roles", tags=["roles"])


@router.get("", response_model=list[RoleRead])
async def list_roles(
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_db),
) -> list[RoleRead]:
    if not (principal.is_platform_admin or "roles.read" in principal.permissions):
        raise api_error(403, "forbidden", "You do not have permission to perform this action.")

    result: list[RoleRead] = []
    for role in await repo.list_roles(session):
        if role.code == ROLE_SUPER_ADMIN and not principal.is_platform_admin:
            continue
        permissions = await repo.list_permission_codes_for_role(session, role.code)
        result.append(
            RoleRead(
                code=role.code,
                name=role.name,
                description=role.description,
                permissions=permissions,
            )
        )
    return result
