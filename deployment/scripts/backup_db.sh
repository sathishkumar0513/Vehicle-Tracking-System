#!/usr/bin/env bash
# SAJO VTS — database backup helper (Phase 0 skeleton; test before relying on it).
# Usage: PGPASSWORD='<sajo_vts_owner password>' ./deployment/scripts/backup_db.sh [output_dir]
# Reads connection settings from the root .env when present.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [ -f "$ROOT_DIR/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$ROOT_DIR/.env"
  set +a
fi

OUT_DIR="${1:-$ROOT_DIR/backups}"
mkdir -p "$OUT_DIR"

DB_NAME="${POSTGRES_DB:-sajo_vts_db}"
DB_HOST="${POSTGRES_HOST:-127.0.0.1}"
DB_PORT="${POSTGRES_PORT:-5432}"
DB_USER="${POSTGRES_OWNER_USER:-sajo_vts_owner}"
: "${PGPASSWORD:?Set PGPASSWORD (owner role password) before running}"

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
TARGET="$OUT_DIR/${DB_NAME}_${STAMP}.dump"

pg_dump -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" -Fc --no-owner -f "$TARGET"
echo "Backup written: $TARGET"
