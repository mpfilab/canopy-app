#!/usr/bin/env bash
# Start (or restart) the canopy app on :8700 — API + built front end on one port.
# Usage: bash run.sh            (logs → logs/server.log, pid → logs/server.pid)
set -eo pipefail
umask 002
ROOT="$(cd "$(dirname "$0")" && pwd)"
PY=/home/claude/.conda/envs/plantcv/bin/python
PORT="${PORT:-8700}"
cd "$ROOT/backend"
if [ -f "$ROOT/logs/server.pid" ] && kill -0 "$(cat "$ROOT/logs/server.pid")" 2>/dev/null; then
  kill "$(cat "$ROOT/logs/server.pid")"; sleep 1
fi
export CANOPY_DATA="$ROOT/data"
# settings of this machine only (not in the repository), e.g. the SSH name of the instrument computer
[ -f "$ROOT/local.env" ] && . "$ROOT/local.env"
# image database (SQLite + PNG tree) shown on the 資料庫 page; read-only for the app
export CANOPY_LIBRARY="${CANOPY_LIBRARY:-/home/claude/data/greenhouse_msi_20261122}"
nohup "$PY" -m uvicorn app:app --host 0.0.0.0 --port "$PORT" >> "$ROOT/logs/server.log" 2>&1 &
echo $! > "$ROOT/logs/server.pid"
echo "started pid $(cat "$ROOT/logs/server.pid") on :$PORT"
