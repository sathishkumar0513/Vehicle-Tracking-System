"""Driver-vehicle assignment: drivers.vehicle_id, index, permission seed.

Revision ID: 0019_driver_vehicle
Revises: 0018_vehicle_cctv
Create Date: 2026-12-30
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0019_driver_vehicle"
down_revision = "0018_vehicle_cctv"
branch_labels = None
depends_on = None

PERMISSION_CODE = "drivers.assign"

ROLE_PERMISSION_MAP: dict[str, tuple[str, ...]] = {
    "company_admin": (PERMISSION_CODE,),
    "fleet_manager": (PERMISSION_CODE,),
}


def seed_uuid(kind: str, code: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"https://sajo-vts.local/seed/{kind}/{code}")


def upgrade() -> None:
    op.add_column(
        "drivers",
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    # The vehicle must belong to the same tenant as the driver. The tenant
    # column is not cleared when the vehicle row is deleted; only vehicle_id is.
    op.execute(
        "ALTER TABLE drivers ADD CONSTRAINT fk_drivers_vehicle_tenant "
        "FOREIGN KEY (tenant_id, vehicle_id) REFERENCES vehicles (tenant_id, id) "
        "ON DELETE SET NULL (vehicle_id)"
    )
    op.create_index("ix_drivers_tenant_vehicle", "drivers", ["tenant_id", "vehicle_id"])

    permissions_table = sa.table(
        "permissions",
        sa.column("id", postgresql.UUID(as_uuid=True)),
        sa.column("code", sa.String),
        sa.column("resource", sa.String),
        sa.column("action", sa.String),
        sa.column("description", sa.Text),
    )
    op.bulk_insert(
        permissions_table,
        [
            {
                "id": seed_uuid("permission", PERMISSION_CODE),
                "code": PERMISSION_CODE,
                "resource": "drivers",
                "action": "assign",
                "description": "Assign and unassign drivers to vehicles",
            }
        ],
    )

    role_permissions_table = sa.table(
        "role_permissions",
        sa.column("role_id", postgresql.UUID(as_uuid=True)),
        sa.column("permission_id", postgresql.UUID(as_uuid=True)),
    )
    op.bulk_insert(
        role_permissions_table,
        [
            {
                "role_id": seed_uuid("role", role_code),
                "permission_id": seed_uuid("permission", PERMISSION_CODE),
            }
            for role_code in ROLE_PERMISSION_MAP
        ],
    )


def downgrade() -> None:
    permission_id = seed_uuid("permission", PERMISSION_CODE)
    op.execute(
        sa.text("DELETE FROM role_permissions WHERE permission_id = :id").bindparams(
            sa.bindparam("id", value=permission_id, type_=postgresql.UUID(as_uuid=True))
        )
    )
    op.execute(
        sa.text("DELETE FROM permissions WHERE id = :id").bindparams(
            sa.bindparam("id", value=permission_id, type_=postgresql.UUID(as_uuid=True))
        )
    )
    op.drop_index("ix_drivers_tenant_vehicle", table_name="drivers")
    op.execute("ALTER TABLE drivers DROP CONSTRAINT IF EXISTS fk_drivers_vehicle_tenant")
    op.drop_column("drivers", "vehicle_id")
