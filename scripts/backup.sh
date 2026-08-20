#!/usr/bin/env bash
# AutoMail nightly backup (Phase 6; ARCH §23; criterion 12).
#
#   pg_dump → gzip → Fernet-encrypted archive under data/backups/, then verify the
#   archive decrypts and prune old ones. Plaintext never lingers on disk: the dump
#   is written to a private temp dir that is removed on every exit path.
#
# Usage: scripts/backup.sh [--keep N] [--dir PATH]
# Schedule with launchd (see docs/SETUP_GUIDE.md) — no cloud, no cost.
set -euo pipefail
cd "$(dirname "$0")/.."

KEEP=14
BACKUP_DIR="data/backups"
while [ $# -gt 0 ]; do
  case "$1" in
    --keep) KEEP="$2"; shift 2 ;;
    --dir)  BACKUP_DIR="$2"; shift 2 ;;
    *) echo "usage: scripts/backup.sh [--keep N] [--dir PATH]" >&2; exit 2 ;;
  esac
done

PY=".venv/bin/python"
[ -x "$PY" ] || { echo "error: .venv missing — run make bootstrap" >&2; exit 1; }

ENV_NAME="$("$PY" -c 'from app.core.config import get_settings; print(get_settings().env)')"
DB_URL="$("$PY" -c 'from app.core.config import get_settings; print(get_settings().database_url)')"
# asyncpg URL → libpq URL for pg_dump
PG_URL="${DB_URL/postgresql+asyncpg:/postgresql:}"

TMPDIR_BK="$(mktemp -d)"
trap 'rm -rf "$TMPDIR_BK"' EXIT INT TERM

STAMP="$("$PY" -c 'from datetime import UTC, datetime; from app.core.backup import archive_name; print(archive_name(datetime.now(UTC)))')"
DUMP="$TMPDIR_BK/dump.sql.gz"
ARCHIVE="$BACKUP_DIR/$STAMP"

echo "dumping $PG_URL"
if command -v pg_dump >/dev/null 2>&1; then
  pg_dump --no-owner --no-privileges "$PG_URL" | gzip -9 > "$DUMP"
else
  # No local client: use the Docker container's pg_dump (bootstrap starts it).
  docker exec automail-db pg_dump --no-owner --no-privileges -U automail automail_dev \
    | gzip -9 > "$DUMP"
fi

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
"$PY" -m app.core.backup --env "$ENV_NAME" encrypt "$DUMP" "$ARCHIVE"
"$PY" -m app.core.backup --env "$ENV_NAME" verify "$ARCHIVE"
"$PY" -m app.core.backup --env "$ENV_NAME" prune "$BACKUP_DIR" --keep "$KEEP"

echo "backup complete: $ARCHIVE"
echo "restore drill: make restore-drill"
