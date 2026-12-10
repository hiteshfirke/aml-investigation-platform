#!/usr/bin/env bash
# Start live mode: migrate, build profiles if missing, then bank + worker + API + dashboard. Ctrl-C stops all.
#
#   ./scripts/start_live.sh                      # API on :8000, dashboard on :5173
#   API_PORT=8100 UI_PORT=5200 ./scripts/start_live.sh
#
# The database is AML_POSTGRES_URI (default: postgres_uri in config/live.yaml). Every child inherits the
# environment as is; this script never creates, prints or stores secrets (AML_INGEST_KEY, passwords).
set -euo pipefail
cd "$(dirname "$0")/.."

API_PORT="${API_PORT:-8000}"
UI_PORT="${UI_PORT:-5173}"
PY="${PYTHON:-.venv/bin/python}"
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
export API_PORT  # read by frontend/vite.config.js for the /api proxy target
[ -n "${AML_POSTGRES_URI:-}" ] && export AML_POSTGRES_URI

nc -z localhost 5432 >/dev/null 2>&1 || { echo "PostgreSQL is not reachable on localhost:5432" >&2; exit 1; }
nc -z localhost 7687 >/dev/null 2>&1 || echo "warning: Neo4j not reachable on :7687 (graph views degrade)" >&2
OLLAMA="${AML_OLLAMA_URL:-http://127.0.0.1:11434}"
curl -sf -m 2 "$OLLAMA/api/tags" >/dev/null 2>&1 || echo "warning: Ollama not reachable at $OLLAMA (template schemes, template narratives)" >&2

"$PY" -m live.db
[ -f models/live_profiles.json ] || "$PY" -m live.profiles

set -m  # job control: each child gets its own process group (npm's vite included) and keeps SIGINT
pids=()
alive() { for p in ${pids[@]+"${pids[@]}"}; do kill -0 "$p" 2>/dev/null && return 0; done; return 1; }
cleanup() {
  trap - INT TERM EXIT
  echo "stopping..."
  for p in ${pids[@]+"${pids[@]}"}; do kill -INT -- "-$p" 2>/dev/null || true; done
  for _ in $(seq 1 40); do alive || break; sleep 0.5; done
  for p in ${pids[@]+"${pids[@]}"}; do kill -KILL -- "-$p" 2>/dev/null || true; done
  wait 2>/dev/null || true
}
trap "cleanup; exit 0" INT TERM
trap cleanup EXIT

"$PY" -m live.bank & pids+=($!)
"$PY" -m live.worker & pids+=($!)   # single instance: never start a second worker on the same database
"$PY" -m uvicorn backend.app:app --host 127.0.0.1 --port "$API_PORT" & pids+=($!)
npm run dev --prefix frontend -- --port "$UI_PORT" --strictPort & pids+=($!)
echo "API http://127.0.0.1:$API_PORT  dashboard http://localhost:$UI_PORT  (press Start on the Live Bank page; Ctrl-C stops everything)"
while true; do  # bash 3.2 has no wait -n: poll, and take everything down when any child dies
  for p in ${pids[@]+"${pids[@]}"}; do kill -0 "$p" 2>/dev/null || { echo "process $p exited" >&2; exit 1; }; done
  sleep 1
done
