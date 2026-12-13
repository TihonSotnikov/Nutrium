#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
mkdir -p logs
exec > >(tee -a logs/local.log) 2>&1
compose=(docker --context colima compose -p nutrium-local -f compose.yaml -f ops/compose.local.yaml)
"${compose[@]}" config --quiet

set -a
source .env
set +a
export DATABASE_URL="postgresql+psycopg://nutrium@127.0.0.1:5432/nutrium"
export PGPASSWORD="$POSTGRES_PASSWORD"
export DELETION_JOURNAL=/tmp/nutrium-local-deletions.jsonl
export SYNTHETIC=true PILOT=true POLZA_KEY= CATALOG_ENABLED=false
export NODUL_RECOGNITION_WEIGHT=0 ROUTERAI_RECOGNITION_WEIGHT=0 ADDITIONAL_RECOGNITION_ROUTES='[]'

cleanup() {
    trap '' HUP INT TERM
    for pid in "${bot_pid:-}" "${worker_pid:-}"; do
        if [[ -n "$pid" ]]; then
            kill -TERM "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    if [[ -n "${stop_database:-}" ]]; then
        "${compose[@]}" stop database || true
    fi
    if [[ -n "${stop_colima:-}" ]]; then
        colima stop || true
    fi
} >> logs/local.log 2>&1

trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

if ! docker --context colima info >/dev/null 2>&1; then
    stop_colima=1
    colima start
fi

stop_database=1
"${compose[@]}" up -d --wait database
uv run --locked alembic upgrade head

# Keep polling on macOS so Telegram requests follow the laptop's active VPN route.
.venv/bin/python -m nutrium.worker &
worker_pid=$!
.venv/bin/python -m nutrium.telegram &
bot_pid=$!
wait "$bot_pid"
