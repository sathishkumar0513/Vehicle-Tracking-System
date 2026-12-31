"""Trip assignment: trips.driver_id, nullable device_id for manual trips.

Revision ID: 0020_trip_driver_assignment
Revises: 0019_driver_vehicle
Create Date: 2026-12-30
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0020_trip_driver_assignment"
down_revision = "0019_driver_vehicle"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "trips",
        sa.Column("driver_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    # The driver must belong to the same tenant. Only driver_id is cleared when
    # the driver row is deleted; tenant_id stays.
    op.execute(
        "ALTER TABLE trips ADD CONSTRAINT fk_trips_driver_tenant "
        "FOREIGN KEY (tenant_id, driver_id) REFERENCES drivers (tenant_id, id) "
        "ON DELETE SET NULL (driver_id)"
    )
    op.create_index("ix_trips_tenant_driver", "trips", ["tenant_id", "driver_id"])

    # Manual trips are recorded without GPS positions, so no device is required.
    op.alter_column(
        "trips",
        "device_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=True,
    )


def downgrade() -> None:
    # Manual trips have no device. Remove them before restoring NOT NULL.
    op.execute("DELETE FROM trips WHERE device_id IS NULL")
    op.alter_column(
        "trips",
        "device_id",
        existing_type=postgresql.UUID(as_uuid=True),
        nullable=False,
    )
    op.drop_index("ix_trips_tenant_driver", table_name="trips")
    op.execute("ALTER TABLE trips DROP CONSTRAINT IF EXISTS fk_trips_driver_tenant")
    op.drop_column("trips", "driver_id")
