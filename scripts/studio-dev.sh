#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

API_HOST="${MERGEFLOW_STUDIO_HOST:-127.0.0.1}"
API_PORT="${MERGEFLOW_STUDIO_PORT:-8420}"

cleanup() {
  if [[ -n "${BACKEND_PID:-}" ]] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill -TERM "$BACKEND_PID" 2>/dev/null || true
    wait "$BACKEND_PID" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

"$ROOT_DIR/.venv/bin/mergeflow" studio start --host "$API_HOST" --port "$API_PORT" --dev &
BACKEND_PID=$!

cd "$ROOT_DIR/apps/studio-web"
npm run dev -- --host 127.0.0.1 --port 5173
