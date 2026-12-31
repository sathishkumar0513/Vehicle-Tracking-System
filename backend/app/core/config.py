"""Application settings loaded from environment variables or .env files."""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """SAJO VTS API settings.

    Reads backend/.env or the project-root .env. Real environment variables
    take priority. No secret has a usable production default.
    """

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "SAJO VTS API"
    app_version: str = "0.2.0"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    database_url: str = "postgresql+asyncpg://sajo_vts_app:change-me@127.0.0.1:5432/sajo_vts_db"
    database_url_migrations: str = "postgresql+psycopg://sajo_vts_owner:change-me@127.0.0.1:5432/sajo_vts_db"
    test_database_url: str = ""
    test_database_url_migrations: str = ""
    redis_url: str = "redis://127.0.0.1:6379/0"

    traccar_enabled: bool = False
    traccar_base_url: str = "http://127.0.0.1:8082"
    traccar_ws_url: str = "ws://127.0.0.1:8082/api/socket"
    traccar_admin_email: str = ""
    traccar_admin_password: str = ""
    traccar_api_timeout_seconds: int = 10
    traccar_client_retries: int = 3
    traccar_client_backoff_seconds: float = 0.5
    traccar_ws_backoff_base_seconds: float = 1.0
    traccar_ws_backoff_max_seconds: float = 60.0
    position_future_skew_seconds: int = 300

    # Alert worker scan interval (offline and unusual stoppage evaluation).
    alert_offline_scan_seconds: int = 60

    # Notification records created for each new alert (comma-separated channels).
    # Only `in_app` has a delivery handler in Phase 1; other channels fail honestly.
    alert_notification_channels: str = "in_app"
    notification_scan_seconds: int = 15

    # Browser live tracking WebSocket.
    tracking_ws_auth_timeout_seconds: float = 10.0
    tracking_ws_poll_seconds: float = 1.0
    tracking_ws_revalidate_seconds: float = 30.0

    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_access_token_minutes: int = 15
    jwt_refresh_token_days: int = 14

    # Login protection (Redis-backed limiter comes when Redis is installed).
    login_max_failed_attempts: int = 5
    login_lockout_minutes: int = 15
    login_rate_limit_per_minute: int = 30

    positions_retention_days: int = 365
    report_export_retention_days: int = 7
    report_export_max_rows: int = 100000
    report_export_rate_limit_per_minute: int = 10
    report_export_quota_per_day: int = 100
    report_cleanup_seconds: int = 3600
    storage_backend: str = "local"
    storage_bucket: str = ""
    storage_region: str = "us-east-1"
    storage_endpoint_url: str = ""
    storage_access_key_id: str = ""
    storage_secret_access_key: str = ""
    storage_signed_url_expiry_seconds: int = 300

    # Vehicle CCTV live stream relay (MediaMTX control API, server side only).
    cctv_relay_api_url: str = "http://127.0.0.1:9997"
    # Internal HLS server used by the backend proxy. Never sent to browsers.
    cctv_relay_hls_url: str = "http://127.0.0.1:8888"
    cctv_relay_timeout_seconds: float = 5.0
    # Lifetime of a signed live link. The player refreshes it automatically.
    cctv_live_token_ttl_seconds: int = 300


@lru_cache
def get_settings() -> Settings:
    return Settings()
