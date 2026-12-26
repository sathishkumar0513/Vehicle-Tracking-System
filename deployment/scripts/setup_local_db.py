"""Create the local SAJO VTS databases, roles and root .env file.

Usage (Git Bash, from the project root):
    POSTGRES_ADMIN_PASSWORD='<postgres password>' python deployment/scripts/setup_local_db.py

Creates:
  - roles sajo_vts_owner (migrations) and sajo_vts_app (runtime, RLS-enforced)
  - database sajo_vts_db (development)
  - database sajo_vts_test (automated tests)

The admin password is read from the environment only. It is never printed
or written to any file. Role passwords and the JWT secret are generated and
stored only in the git-ignored root .env file.

Idempotent: safe to run again. Existing secrets in .env are reused.
"""

from __future__ import annotations

import json
import os
import secrets
import string
import sys
from pathlib import Path

try:
    import psycopg
    from psycopg import sql
except ImportError:  # pragma: no cover
    sys.exit("psycopg is required: pip install 'psycopg[binary]'")

ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = ROOT / ".env"

HOST = os.environ.get("POSTGRES_HOST", "127.0.0.1")
PORT = int(os.environ.get("POSTGRES_PORT", "5432"))
ADMIN_USER = os.environ.get("POSTGRES_ADMIN_USER", "postgres")
ADMIN_PASSWORD = os.environ.get("POSTGRES_ADMIN_PASSWORD")

DB_NAME = "sajo_vts_db"
TEST_DB_NAME = "sajo_vts_test"
OWNER_ROLE = "sajo_vts_owner"
APP_ROLE = "sajo_vts_app"
REQUIRED_EXTENSIONS = ("pgcrypto", "uuid-ossp")


def generate_secret(length: int = 40) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def format_env_value(value: str) -> str:
    """Quote values so bash sourcing, python-dotenv and Compose all read them the same.

    Single quotes are preferred (JSON like CORS_ORIGINS stays intact without
    backslashes). Double quotes are a fallback when a value contains a single quote.
    """
    if value == "":
        return ""
    if any(ch.isspace() for ch in value) or value[0] in "[{#\"'":
        if "'" not in value:
            return f"'{value}'"
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return value


def _unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] == "'":
        return value[1:-1]
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return value


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = _unquote(value)
    return values


def role_exists(cur: psycopg.Cursor, name: str) -> bool:
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,))
    return cur.fetchone() is not None


def ensure_role(cur: psycopg.Cursor, name: str, password: str) -> None:
    action = "ALTER" if role_exists(cur, name) else "CREATE"
    cur.execute(
        sql.SQL(
            f"{action} ROLE {{}} WITH LOGIN PASSWORD {{}} "
            "NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS"
        ).format(sql.Identifier(name), sql.Literal(password))
    )


def ensure_database(cur: psycopg.Cursor, name: str) -> None:
    cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,))
    if cur.fetchone() is None:
        cur.execute(
            sql.SQL("CREATE DATABASE {} WITH OWNER = {} ENCODING = 'UTF8' TEMPLATE = template0").format(
                sql.Identifier(name), sql.Identifier(OWNER_ROLE)
            )
        )
        print(f"Created database {name}.")
    else:
        cur.execute(
            sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                sql.Identifier(name), sql.Identifier(OWNER_ROLE)
            )
        )
        print(f"Database {name} already exists.")

    cur.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(name)))
    for role in (OWNER_ROLE, APP_ROLE):
        cur.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                sql.Identifier(name), sql.Identifier(role)
            )
        )


def initialize_database(admin_conn: dict, dbname: str) -> list[str]:
    """Set schema privileges, default privileges and extensions. Returns warnings."""
    warnings: list[str] = []
    with psycopg.connect(dbname=dbname, **admin_conn) as conn:
        with conn.cursor() as cur:
            cur.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
            cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(APP_ROLE)))
            for ext in REQUIRED_EXTENSIONS:
                cur.execute(sql.SQL("CREATE EXTENSION IF NOT EXISTS {}").format(sql.Identifier(ext)))
            try:
                cur.execute("CREATE EXTENSION IF NOT EXISTS postgis")
            except psycopg.Error as exc:
                warnings.append(
                    f"PostGIS is not available locally in {dbname} ({exc.diag.message_primary}). "
                    "Spatial features need PostGIS before geofence work."
                )
            cur.execute(
                sql.SQL(
                    "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
                    "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
                ).format(sql.Identifier(OWNER_ROLE), sql.Identifier(APP_ROLE))
            )
            cur.execute(
                sql.SQL(
                    "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
                    "GRANT USAGE, SELECT ON SEQUENCES TO {}"
                ).format(sql.Identifier(OWNER_ROLE), sql.Identifier(APP_ROLE))
            )
    return warnings


def main() -> int:
    if not ADMIN_PASSWORD:
        print("ERROR: set POSTGRES_ADMIN_PASSWORD in the environment.", file=sys.stderr)
        return 1

    env = read_env_file(ENV_PATH)
    owner_pw = env.get("POSTGRES_OWNER_PASSWORD") or generate_secret()
    app_pw = env.get("POSTGRES_APP_PASSWORD") or generate_secret()

    admin_conn = dict(host=HOST, port=PORT, user=ADMIN_USER, password=ADMIN_PASSWORD, autocommit=True)
    try:
        with psycopg.connect(dbname="postgres", **admin_conn) as conn:
            with conn.cursor() as cur:
                ensure_role(cur, OWNER_ROLE, owner_pw)
                ensure_role(cur, APP_ROLE, app_pw)
                ensure_database(cur, DB_NAME)
                ensure_database(cur, TEST_DB_NAME)

        warnings = initialize_database(admin_conn, DB_NAME)
        warnings += initialize_database(admin_conn, TEST_DB_NAME)
    except psycopg.Error as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    for warning in warnings:
        print(f"WARNING: {warning}")

    owner_url = f"postgresql+psycopg://{OWNER_ROLE}:{owner_pw}@{HOST}:{PORT}/{DB_NAME}"
    app_url = f"postgresql+asyncpg://{APP_ROLE}:{app_pw}@{HOST}:{PORT}/{DB_NAME}"
    test_owner_url = f"postgresql+psycopg://{OWNER_ROLE}:{owner_pw}@{HOST}:{PORT}/{TEST_DB_NAME}"
    test_app_url = f"postgresql+asyncpg://{APP_ROLE}:{app_pw}@{HOST}:{PORT}/{TEST_DB_NAME}"
    cors = json.dumps(["http://localhost:5173", "http://127.0.0.1:5173"])

    managed: dict[str, str] = {
        "POSTGRES_HOST": HOST,
        "POSTGRES_PORT": str(PORT),
        "POSTGRES_DB": DB_NAME,
        "POSTGRES_OWNER_USER": OWNER_ROLE,
        "POSTGRES_OWNER_PASSWORD": owner_pw,
        "POSTGRES_APP_USER": APP_ROLE,
        "POSTGRES_APP_PASSWORD": app_pw,
        "DATABASE_URL": app_url,
        "DATABASE_URL_MIGRATIONS": owner_url,
        "TEST_DATABASE_URL": test_app_url,
        "TEST_DATABASE_URL_MIGRATIONS": test_owner_url,
        # Always regenerated so legacy escaping can never break JSON parsing.
        "CORS_ORIGINS": cors,
    }

    defaults: dict[str, str] = {
        "APP_ENV": "development",
        "APP_NAME": "SAJO VTS API",
        "API_V1_PREFIX": "/api/v1",
        "CORS_ORIGINS": cors,
        "REDIS_URL": "redis://127.0.0.1:6379/0",
        "TRACCAR_ENABLED": "false",
        "TRACCAR_DB_NAME": "traccar",
        "TRACCAR_DB_USER": "traccar",
        "TRACCAR_DB_PASSWORD": env.get("TRACCAR_DB_PASSWORD") or generate_secret(),
        "TRACCAR_BASE_URL": "http://127.0.0.1:8082",
        "TRACCAR_WS_URL": "ws://127.0.0.1:8082/api/socket",
        "TRACCAR_ADMIN_EMAIL": "admin@example.com",
        "TRACCAR_ADMIN_PASSWORD": "change-me",
        "TRACCAR_API_TIMEOUT_SECONDS": "10",
        "TRACCAR_CLIENT_RETRIES": "3",
        "TRACCAR_CLIENT_BACKOFF_SECONDS": "0.5",
        "TRACCAR_WS_BACKOFF_BASE_SECONDS": "1.0",
        "TRACCAR_WS_BACKOFF_MAX_SECONDS": "60",
        "POSITION_FUTURE_SKEW_SECONDS": "300",
        "TRACKING_WS_AUTH_TIMEOUT_SECONDS": "10",
        "TRACKING_WS_POLL_SECONDS": "1.0",
        "TRACKING_WS_REVALIDATE_SECONDS": "30",
        "ALERT_OFFLINE_SCAN_SECONDS": "60",
        "JWT_SECRET_KEY": env.get("JWT_SECRET_KEY") or generate_secret(64),
        "JWT_ALGORITHM": "HS256",
        "JWT_ACCESS_TOKEN_MINUTES": "15",
        "JWT_REFRESH_TOKEN_DAYS": "14",
        "LOGIN_MAX_FAILED_ATTEMPTS": "5",
        "LOGIN_LOCKOUT_MINUTES": "15",
        "LOGIN_RATE_LIMIT_PER_MINUTE": "30",
        "POSITIONS_RETENTION_DAYS": "365",
    }

    merged = {**defaults, **env, **managed}
    lines = [
        "# Local SAJO VTS environment. Generated by deployment/scripts/setup_local_db.py.",
        "# This file contains secrets. It is git-ignored. Do not share or commit it.",
        "",
    ]
    for key, value in merged.items():
        lines.append(f"{key}={format_env_value(value)}")
    ENV_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    try:
        os.chmod(ENV_PATH, 0o600)
    except OSError:
        pass

    print(f"Wrote {ENV_PATH} with generated local credentials.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
