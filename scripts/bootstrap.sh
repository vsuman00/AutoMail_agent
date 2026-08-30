#!/usr/bin/env bash
# AutoMail Phase-0 bootstrap: venv, deps, Docker Postgres, keychain master key, migrate.
set -euo pipefail
cd "$(dirname "$0")/.."

PYBIN="$(command -v python3.13 || command -v python3.12 || true)"
if [ -z "$PYBIN" ]; then
  echo "error: need Python 3.12+ (e.g. brew install python@3.13)" >&2
  exit 1
fi

if [ ! -d .venv ]; then
  uv venv --python "$PYBIN" .venv
fi
uv pip install --python .venv/bin/python -e '.[dev]'

docker compose -f compose.yml up -d db
echo "waiting for postgres..."
for _ in $(seq 1 30); do
  if docker exec automail-db pg_isready -U automail -d automail_dev -q 2>/dev/null; then
    break
  fi
  sleep 1
done
docker exec automail-db pg_isready -U automail -d automail_dev -q
docker exec automail-db createdb -U automail automail_test 2>/dev/null || true

.venv/bin/python - <<'PY'
import keyring

from app.core.crypto import KEYRING_ITEM, KEYRING_SERVICE, generate_master_key

if keyring.get_password(KEYRING_SERVICE, KEYRING_ITEM):
    print("master key already present in keychain")
else:
    keyring.set_password(KEYRING_SERVICE, KEYRING_ITEM, generate_master_key())
    print("master key stored in macOS Keychain (automail/master-key)")
PY

if [ ! -f .env ]; then
  cp .env.example .env
  echo "created .env from .env.example"
fi

.venv/bin/alembic upgrade head

echo "bootstrap OK — next: docs/SETUP_GUIDE.md (Google Cloud + optional LLM key)"
