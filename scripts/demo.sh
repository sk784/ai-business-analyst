#!/usr/bin/env bash
# Explicit, zero-paid-API local demo. macOS/Linux. No auto-download on run.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
case "${1:-}" in
 doctor)
   printf 'OS / architecture: %s / %s\n' "$(uname -s)" "$(uname -m)"
   if [ "$(uname -s)" = Darwin ]; then
     printf 'RAM bytes: '; sysctl -n hw.memsize
     printf 'Apple Silicon: '; sysctl -n hw.optional.arm64 2>/dev/null || true
   elif [ -r /proc/meminfo ]; then
     grep '^MemTotal:' /proc/meminfo
   fi
   for cmd in uv python3 node npm git; do
     if command -v "$cmd" >/dev/null 2>&1; then printf '%s: ' "$cmd"; "$cmd" --version; else printf '%s: not installed\n' "$cmd"; fi
   done
   if [ -x backend/.venv/bin/python ]; then backend/.venv/bin/python --version; else echo 'Backend environment: not installed'; fi
   if [ -f frontend/dist/index.html ]; then echo 'Web build: present'; else echo 'Web build: absent (run setup)'; fi
   echo 'Paid API: disabled; run uses only loopback, offline rules and volatile data.'
   ;;
 setup)
   command -v uv >/dev/null || { echo 'Install uv first (see docs/mac-quickstart.md)' >&2; exit 1; }
   (cd backend && uv sync --locked --no-dev)
   if [ ! -f frontend/dist/index.html ]; then
     command -v npm >/dev/null || { echo 'Git clone requires Node.js 24 and npm to build frontend' >&2; exit 1; }
     (cd frontend && npm ci --no-audit --no-fund && npm run build)
   fi
   echo 'Ready. ./scripts/demo.sh run'
   ;;
 run)
   [ -x backend/.venv/bin/python ] && [ -f frontend/dist/index.html ] || { echo 'Run ./scripts/demo.sh setup first' >&2; exit 1; }
   echo 'Offline demo: http://127.0.0.1:8000 (Ctrl-C stops; data is lost)'
   cd backend
   # Explicitly override inherited flags; no paid credentials used.
   DB_REQUIRED=false LOCAL_PLANNER=false LOCAL_EMBEDDINGS=false ASSISTANT_ENGINE=reference \
     exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
   ;;
 *)
   echo "Usage: $0 doctor|setup|run" >&2; exit 2 ;;
esac
