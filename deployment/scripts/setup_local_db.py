"""Create the local SAJO VTS database, roles and root .env file.

Usage (Git Bash, from the project root):
    POSTGRES_ADMIN_PASSWORD='<postgres password>' python deployment/scripts/setup_local_db.py

The admin password is read from the environment only. It is never printed
or written to any file. Role passwords are generated and stored only in the
git-ignored root .env file.

Idempotent: safe to run again. Existing role passwords in .env are reused.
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
OWNER_ROLE = "sajo_vts_owner"
APP_ROLE = "sajo_vts_app"


def generate_secret(length: int = 40) -> str:
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def format_env_value(value: str) -> str:
    """Quote values with spaces or special characters so bash can source .env."""
    if value == "":
        return ""
    if any(ch.isspace() for ch in value) or value[0] in "[{#\"'":
        escaped = value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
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
        values[key.strip()] = value.strip()
    return values


def role_exists(cur: psycopg.Cursor, name: str) -> bool:
    cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,))
    return cur.fetchone() is not None


def ensure_role(cur: psycopg.Cursor, name: str, password: str) -> None:
    if role_exists(cur, name):
        cur.execute(
            sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS").format(
                sql.Identifier(name), sql.Literal(password)
            )
        )
    else:
        cur.execute(
            sql.SQL("CREATE ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS").format(
                sql.Identifier(name), sql.Literal(password)
            )
        )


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

                cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (DB_NAME,))
                if cur.fetchone() is None:
                    cur.execute(
                        sql.SQL("CREATE DATABASE {} WITH OWNER = {} ENCODING = 'UTF8' TEMPLATE = template0").format(
                            sql.Identifier(DB_NAME), sql.Identifier(OWNER_ROLE)
                        )
                    )
                    print(f"Created database {DB_NAME}.")
                else:
                    cur.execute(
                        sql.SQL("ALTER DATABASE {} OWNER TO {}").format(
                            sql.Identifier(DB_NAME), sql.Identifier(OWNER_ROLE)
                        )
                    )
                    print(f"Database {DB_NAME} already exists.")

                cur.execute(
                    sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(sql.Identifier(DB_NAME))
                )
                for role in (OWNER_ROLE, APP_ROLE):
                    cur.execute(
                        sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(
                            sql.Identifier(DB_NAME), sql.Identifier(role)
                        )
                    )

        with psycopg.connect(dbname=DB_NAME, **admin_conn) as conn:
            with conn.cursor() as cur:
                cur.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
                cur.execute(
                    sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(APP_ROLE))
                )
                for ext in ("pgcrypto", "uuid-ossp"):
                    cur.execute(sql.SQL("CREATE EXTENSION IF NOT EXISTS {}").format(sql.Identifier(ext)))
                    print(f"Extension {ext}: ready.")
                try:
                    cur.execute("CREATE EXTENSION IF NOT EXISTS postgis")
                    print("Extension postgis: ready.")
                except psycopg.Error as exc:
                    print(f"WARNING: PostGIS is not available locally ({exc.diag.message_primary}).")
                    print("         Spatial features need PostGIS before Phase 1 geofence work.")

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
    except psycopg.Error as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    owner_url = f"postgresql+psycopg://{OWNER_ROLE}:{owner_pw}@{HOST}:{PORT}/{DB_NAME}"
    app_url = f"postgresql+asyncpg://{APP_ROLE}:{app_pw}@{HOST}:{PORT}/{DB_NAME}"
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
    }

    defaults: dict[str, str] = {
        "APP_ENV": "development",
        "APP_NAME": "SAJO VTS API",
        "API_V1_PREFIX": "/api/v1",
        "CORS_ORIGINS": cors,
        "REDIS_URL": "redis://127.0.0.1:6379/0",
        "TRACCAR_DB_NAME": "traccar",
        "TRACCAR_DB_USER": "traccar",
        "TRACCAR_DB_PASSWORD": env.get("TRACCAR_DB_PASSWORD") or generate_secret(),
        "TRACCAR_BASE_URL": "http://127.0.0.1:8082",
        "TRACCAR_WS_URL": "ws://127.0.0.1:8082/api/socket",
        "TRACCAR_ADMIN_EMAIL": "admin@example.com",
        "TRACCAR_ADMIN_PASSWORD": "change-me",
        "TRACCAR_API_TIMEOUT_SECONDS": "10",
        "JWT_SECRET_KEY": env.get("JWT_SECRET_KEY") or generate_secret(64),
        "JWT_ACCESS_TOKEN_MINUTES": "15",
        "JWT_REFRESH_TOKEN_DAYS": "14",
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
    print("Next: pip install -r backend/requirements.txt, then run the API.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
