#!/usr/bin/env bash
# SAJO VTS — database restore helper (Phase 0 skeleton; test before relying on it).
# NEVER run against production without explicit authorization.
# Usage: PGPASSWORD='<owner password>' ./deployment/scripts/restore_db.sh <backup.dump> <target_db>
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
if [ -f "$ROOT_DIR/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$ROOT_DIR/.env"
  set +a
fi

DUMP_FILE="${1:?Usage: restore_db.sh <backup.dump> <target_db>}"
TARGET_DB="${2:?Usage: restore_db.sh <backup.dump> <target_db>}"
DB_HOST="${POSTGRES_HOST:-127.0.0.1}"
DB_PORT="${POSTGRES_PORT:-5432}"
DB_USER="${POSTGRES_OWNER_USER:-sajo_vts_owner}"
: "${PGPASSWORD:?Set PGPASSWORD (owner role password) before running}"

if [ ! -f "$DUMP_FILE" ]; then
  echo "ERROR: backup file not found: $DUMP_FILE" >&2
  exit 1
fi

echo "Restoring $DUMP_FILE into $TARGET_DB on $DB_HOST:$DB_PORT ..."
pg_restore -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$TARGET_DB" \
  --no-owner --exit-on-error "$DUMP_FILE"
echo "Restore finished. Run smoke checks and verify tenant isolation."
