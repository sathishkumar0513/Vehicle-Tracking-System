"""Vehicle CCTV models: cameras and recordings."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class CctvCamera(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "cctv_cameras"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_cctv_cameras_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_cctv_cameras_tenant_id_companies",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_cctv_cameras_vehicle_tenant",
            ondelete="CASCADE",
        ),
        Index(
            "uq_cctv_cameras_vehicle_channel_active",
            "tenant_id",
            "vehicle_id",
            "channel",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index("ix_cctv_cameras_tenant_id", "tenant_id"),
        Index("ix_cctv_cameras_tenant_vehicle", "tenant_id", "vehicle_id"),
        CheckConstraint(
            "position IN ('front', 'rear', 'left', 'right', 'cabin', 'other')",
            name="position_valid",
        ),
        CheckConstraint("status IN ('active', 'inactive', 'faulty')", name="status_valid"),
        CheckConstraint(
            "stream_protocol IN ('rtsp', 'hls', 'webrtc', 'http')",
            name="stream_protocol_valid",
        ),
        CheckConstraint("channel >= 1 AND channel <= 64", name="channel_valid"),
        CheckConstraint("fps IS NULL OR (fps >= 1 AND fps <= 120)", name="fps_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    channel: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    position: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'front'"))
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default=text("'active'"))
    stream_url: Mapped[str] = mapped_column(Text, nullable=False)
    stream_protocol: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'rtsp'")
    )
    resolution: Mapped[str | None] = mapped_column(String(20))
    fps: Mapped[int | None] = mapped_column(SmallInteger)
    recording_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CctvRecording(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "cctv_recordings"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_cctv_recordings_tenant_id_id"),
        ForeignKeyConstraint(
            ["tenant_id"],
            ["companies.id"],
            name="fk_cctv_recordings_tenant_id_companies",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "camera_id"],
            ["cctv_cameras.tenant_id", "cctv_cameras.id"],
            name="fk_cctv_recordings_camera_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicles.tenant_id", "vehicles.id"],
            name="fk_cctv_recordings_vehicle_tenant",
            ondelete="CASCADE",
        ),
        Index("ix_cctv_recordings_tenant_start", "tenant_id", text("started_at DESC")),
        Index(
            "ix_cctv_recordings_tenant_camera_start",
            "tenant_id",
            "camera_id",
            text("started_at DESC"),
        ),
        Index(
            "ix_cctv_recordings_tenant_vehicle_start",
            "tenant_id",
            "vehicle_id",
            text("started_at DESC"),
        ),
        CheckConstraint("format IN ('mp4', 'hls', 'mkv')", name="format_valid"),
        CheckConstraint(
            "trigger IN ('manual', 'schedule', 'event', 'motion')", name="trigger_valid"
        ),
        CheckConstraint("status IN ('available', 'failed')", name="status_valid"),
        CheckConstraint("ended_at IS NULL OR ended_at >= started_at", name="end_after_start"),
        CheckConstraint(
            "duration_seconds IS NULL OR duration_seconds >= 0",
            name="duration_non_negative",
        ),
        CheckConstraint(
            "file_size_bytes IS NULL OR file_size_bytes >= 0",
            name="size_non_negative",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    camera_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    vehicle_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    storage_path: Mapped[str | None] = mapped_column(Text)
    playback_url: Mapped[str | None] = mapped_column(Text)
    format: Mapped[str] = mapped_column(String(10), nullable=False, server_default=text("'mp4'"))
    trigger: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'manual'")
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default=text("'available'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
