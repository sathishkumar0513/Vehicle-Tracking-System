"""Vehicle CCTV schemas: cameras, live stream, recordings."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from pydantic import BaseModel, Field, field_validator, model_validator

CAMERA_POSITIONS = ("front", "rear", "left", "right", "cabin", "other")
CAMERA_STATUSES = ("active", "inactive", "faulty")
STREAM_PROTOCOLS = ("rtsp", "hls", "webrtc", "http")
RECORDING_FORMATS = ("mp4", "hls", "mkv")
RECORDING_TRIGGERS = ("manual", "schedule", "event", "motion")
RECORDING_STATUSES = ("available", "failed")


def _choice(value: str, allowed: tuple[str, ...], label: str) -> str:
    normalized = value.strip().lower()
    if normalized not in allowed:
        raise ValueError(f"{label} must be one of: {', '.join(allowed)}.")
    return normalized


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _validate_name(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Camera name must not be blank.")
    return cleaned


def _validate_stream_url(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Stream URL must not be blank.")
    return cleaned


class CameraCreate(BaseModel):
    vehicle_id: uuid.UUID
    name: str = Field(min_length=1, max_length=100)
    channel: int = Field(ge=1, le=64)
    position: str = Field(default="front", max_length=20)
    status: str = Field(default="active", max_length=20)
    stream_url: str = Field(min_length=1, max_length=500)
    stream_protocol: str = Field(default="rtsp", max_length=20)
    resolution: str | None = Field(default=None, max_length=20)
    fps: int | None = Field(default=None, ge=1, le=120)
    recording_enabled: bool = True

    _norm_name = field_validator("name")(_validate_name)
    _norm_stream_url = field_validator("stream_url")(_validate_stream_url)
    _norm_position = field_validator("position")(lambda v: _choice(v, CAMERA_POSITIONS, "Position"))
    _norm_status = field_validator("status")(lambda v: _choice(v, CAMERA_STATUSES, "Status"))
    _norm_protocol = field_validator("stream_protocol")(
        lambda v: _choice(v, STREAM_PROTOCOLS, "Stream protocol")
    )
    _norm_resolution = field_validator("resolution")(_clean_text)


class CameraUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    channel: int | None = Field(default=None, ge=1, le=64)
    position: str | None = Field(default=None, max_length=20)
    status: str | None = Field(default=None, max_length=20)
    stream_url: str | None = Field(default=None, min_length=1, max_length=500)
    stream_protocol: str | None = Field(default=None, max_length=20)
    resolution: str | None = Field(default=None, max_length=20)
    fps: int | None = Field(default=None, ge=1, le=120)
    recording_enabled: bool | None = None

    @field_validator("name")
    @classmethod
    def _norm_name(cls, value: str | None) -> str | None:
        return _validate_name(value) if value is not None else None

    @field_validator("stream_url")
    @classmethod
    def _norm_stream_url(cls, value: str | None) -> str | None:
        return _validate_stream_url(value) if value is not None else None

    @field_validator("position")
    @classmethod
    def _norm_position(cls, value: str | None) -> str | None:
        return _choice(value, CAMERA_POSITIONS, "Position") if value is not None else None

    @field_validator("status")
    @classmethod
    def _norm_status(cls, value: str | None) -> str | None:
        return _choice(value, CAMERA_STATUSES, "Status") if value is not None else None

    @field_validator("stream_protocol")
    @classmethod
    def _norm_protocol(cls, value: str | None) -> str | None:
        return (
            _choice(value, STREAM_PROTOCOLS, "Stream protocol") if value is not None else None
        )

    @field_validator("resolution")
    @classmethod
    def _norm_resolution(cls, value: str | None) -> str | None:
        return _clean_text(value)


class CameraRead(BaseModel):
    id: uuid.UUID
    vehicle_id: uuid.UUID
    registration_number: str | None
    name: str
    channel: int
    position: str
    status: str
    stream_url: str
    stream_protocol: str
    resolution: str | None
    fps: int | None
    recording_enabled: bool
    last_seen_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CameraLiveRead(BaseModel):
    camera_id: uuid.UUID
    vehicle_id: uuid.UUID
    registration_number: str | None
    name: str
    status: str
    stream_protocol: str
    stream_url: str
    relayed: bool = False
    expires_in_seconds: int | None = None
    available: bool


class RecordingCreate(BaseModel):
    camera_id: uuid.UUID
    started_at: datetime
    ended_at: datetime | None = None
    file_size_bytes: int | None = Field(default=None, ge=0)
    storage_path: str | None = Field(default=None, max_length=500)
    playback_url: str | None = Field(default=None, max_length=500)
    format: str = Field(default="mp4", max_length=10)
    trigger: str = Field(default="manual", max_length=20)
    status: str = Field(default="available", max_length=20)

    _norm_format = field_validator("format")(lambda v: _choice(v, RECORDING_FORMATS, "Format"))
    _norm_trigger = field_validator("trigger")(
        lambda v: _choice(v, RECORDING_TRIGGERS, "Trigger")
    )
    _norm_status = field_validator("status")(
        lambda v: _choice(v, RECORDING_STATUSES, "Status")
    )
    _norm_storage_path = field_validator("storage_path")(_clean_text)
    _norm_playback_url = field_validator("playback_url")(_clean_text)

    @model_validator(mode="after")
    def _validate_times(self) -> "RecordingCreate":
        if self.ended_at is None:
            return self
        started = self.started_at
        ended = self.ended_at
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        if ended.tzinfo is None:
            ended = ended.replace(tzinfo=timezone.utc)
        if ended < started:
            raise ValueError("ended_at must be on or after started_at.")
        return self


class RecordingRead(BaseModel):
    id: uuid.UUID
    camera_id: uuid.UUID
    camera_name: str
    vehicle_id: uuid.UUID
    registration_number: str | None
    started_at: datetime
    ended_at: datetime | None
    duration_seconds: int | None
    file_size_bytes: int | None
    storage_path: str | None
    playback_url: str | None
    format: str
    trigger: str
    status: str
    created_at: datetime


class RecordingPlaybackRead(BaseModel):
    recording_id: uuid.UUID
    format: str
    playback_url: str | None
    storage_path: str | None
    available: bool
