#!/usr/bin/env bash
# Offline demo on a throwaway SQLite DB. Never touches db.sqlite3. Mock Slack only (C-022).
set -euo pipefail
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
export WORLD_ALERT_DB="$tmp/demo.sqlite3"
uv run python manage.py migrate --noinput -v 0
uv run python manage.py demo

# The deploy-settings check lives in scripts/verify.sh (C-032).
