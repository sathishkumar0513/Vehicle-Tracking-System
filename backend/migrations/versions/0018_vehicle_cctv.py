"""Vehicle CCTV: cameras, recordings, RLS, permissions.

Revision ID: 0018_vehicle_cctv
Revises: 0017_report_export_status
Create Date: 2026-12-30
"""

from __future__ import annotations

import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0018_vehicle_cctv"
down_revision = "0017_report_export_status"
branch_labels = None
depends_on = None

APP_ROLE = "sajo_vts_app"

PERMISSION_SEED: list[tuple[str, str, str, str]] = [
    ("cctv.read", "cctv", "read", "View vehicle CCTV cameras, live streams and recordings"),
    ("cctv.manage", "cctv", "manage", "Manage vehicle CCTV cameras and recordings"),
]

ROLE_PERMISSION_MAP: dict[str, tuple[str, ...]] = {
    "company_admin": ("cctv.read", "cctv.manage"),
    "fleet_manager": ("cctv.read", "cctv.manage"),
    "dispatcher": ("cctv.read",),
    "viewer": ("cctv.read",),
}


def seed_uuid(kind: str, code: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"https://sajo-vts.local/seed/{kind}/{code}")


def upgrade() -> None:
    op.create_table(
        "cctv_cameras",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("channel", sa.SmallInteger(), nullable=False),
        sa.Column("position", sa.String(length=20), server_default=sa.text("'front'"), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column("stream_url", sa.Text(), nullable=False),
        sa.Column("stream_protocol", sa.String(length=20), server_default=sa.text("'rtsp'"), nullable=False),
        sa.Column("resolution", sa.String(length=20), nullable=True),
        sa.Column("fps", sa.SmallInteger(), nullable=True),
        sa.Column("recording_enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_cctv_cameras"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_cctv_cameras_tenant_id_id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_cctv_cameras_tenant_id_companies", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_cctv_cameras_vehicle_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], name="fk_cctv_cameras_created_by_users", ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], name="fk_cctv_cameras_updated_by_users", ondelete="SET NULL"),
        sa.CheckConstraint("position IN ('front', 'rear', 'left', 'right', 'cabin', 'other')", name="ck_cctv_cameras_position_valid"),
        sa.CheckConstraint("status IN ('active', 'inactive', 'faulty')", name="ck_cctv_cameras_status_valid"),
        sa.CheckConstraint("stream_protocol IN ('rtsp', 'hls', 'webrtc', 'http')", name="ck_cctv_cameras_stream_protocol_valid"),
        sa.CheckConstraint("channel >= 1 AND channel <= 64", name="ck_cctv_cameras_channel_valid"),
        sa.CheckConstraint("fps IS NULL OR (fps >= 1 AND fps <= 120)", name="ck_cctv_cameras_fps_valid"),
    )
    op.create_index(
        "uq_cctv_cameras_vehicle_channel_active",
        "cctv_cameras",
        ["tenant_id", "vehicle_id", "channel"],
        unique=True,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index("ix_cctv_cameras_tenant_id", "cctv_cameras", ["tenant_id"])
    op.create_index("ix_cctv_cameras_tenant_vehicle", "cctv_cameras", ["tenant_id", "vehicle_id"])

    op.create_table(
        "cctv_recordings",
        sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("camera_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("vehicle_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("duration_seconds", sa.Integer(), nullable=True),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=True),
        sa.Column("storage_path", sa.Text(), nullable=True),
        sa.Column("playback_url", sa.Text(), nullable=True),
        sa.Column("format", sa.String(length=10), server_default=sa.text("'mp4'"), nullable=False),
        sa.Column("trigger", sa.String(length=20), server_default=sa.text("'manual'"), nullable=False),
        sa.Column("status", sa.String(length=20), server_default=sa.text("'available'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id", name="pk_cctv_recordings"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_cctv_recordings_tenant_id_id"),
        sa.ForeignKeyConstraint(["tenant_id"], ["companies.id"], name="fk_cctv_recordings_tenant_id_companies", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "camera_id"],
            ["cctv_cameras.tenant_id", "cctv_cameras.id"],
            name="fk_cctv_recordings_camera_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_cctv_recordings_vehicle_tenant",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("format IN ('mp4', 'hls', 'mkv')", name="ck_cctv_recordings_format_valid"),
        sa.CheckConstraint("trigger IN ('manual', 'schedule', 'event', 'motion')", name="ck_cctv_recordings_trigger_valid"),
        sa.CheckConstraint("status IN ('available', 'failed')", name="ck_cctv_recordings_status_valid"),
        sa.CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="ck_cctv_recordings_end_after_start"),
        sa.CheckConstraint("duration_seconds IS NULL OR duration_seconds >= 0", name="ck_cctv_recordings_duration_non_negative"),
        sa.CheckConstraint("file_size_bytes IS NULL OR file_size_bytes >= 0", name="ck_cctv_recordings_size_non_negative"),
    )
    op.create_index("ix_cctv_recordings_tenant_start", "cctv_recordings", ["tenant_id", sa.text("started_at DESC")])
    op.create_index(
        "ix_cctv_recordings_tenant_camera_start",
        "cctv_recordings",
        ["tenant_id", "camera_id", sa.text("started_at DESC")],
    )
    op.create_index(
        "ix_cctv_recordings_tenant_vehicle_start",
        "cctv_recordings",
        ["tenant_id", "vehicle_id", sa.text("started_at DESC")],
    )

    for table in ("cctv_cameras", "cctv_recordings"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant_isolation ON {table} FOR ALL
            USING (tenant_id = app_current_tenant_id())
            WITH CHECK (tenant_id = app_current_tenant_id())
            """
        )

    # ---------- Seed permissions and role mappings ----------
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
                "id": seed_uuid("permission", code),
                "code": code,
                "resource": resource,
                "action": action,
                "description": description,
            }
            for code, resource, action, description in PERMISSION_SEED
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
                "permission_id": seed_uuid("permission", perm_code),
            }
            for role_code, perm_codes in ROLE_PERMISSION_MAP.items()
            for perm_code in perm_codes
        ],
    )


def downgrade() -> None:
    permission_ids = [seed_uuid("permission", code) for code, *_ in PERMISSION_SEED]
    op.execute(
        sa.text("DELETE FROM role_permissions WHERE permission_id = ANY(:ids)").bindparams(
            sa.bindparam("ids", value=permission_ids, type_=postgresql.ARRAY(postgresql.UUID(as_uuid=True)))
        )
    )
    op.execute(
        sa.text("DELETE FROM permissions WHERE id = ANY(:ids)").bindparams(
            sa.bindparam("ids", value=permission_ids, type_=postgresql.ARRAY(postgresql.UUID(as_uuid=True)))
        )
    )
    for table in ("cctv_recordings", "cctv_cameras"):
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
