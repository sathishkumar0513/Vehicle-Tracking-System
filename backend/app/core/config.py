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
    app_version: str = "0.1.0"
    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"

    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    database_url: str = "postgresql+asyncpg://sajo_vts_app:change-me@127.0.0.1:5432/sajo_vts_db"
    database_url_migrations: str = "postgresql+psycopg://sajo_vts_owner:change-me@127.0.0.1:5432/sajo_vts_db"
    redis_url: str = "redis://127.0.0.1:6379/0"

    traccar_base_url: str = "http://127.0.0.1:8082"
    traccar_ws_url: str = "ws://127.0.0.1:8082/api/socket"
    traccar_admin_email: str = ""
    traccar_admin_password: str = ""
    traccar_api_timeout_seconds: int = 10

    jwt_secret_key: str = ""
    jwt_access_token_minutes: int = 15
    jwt_refresh_token_days: int = 14

    positions_retention_days: int = 365


@lru_cache
def get_settings() -> Settings:
    return Settings()
