#!/usr/bin/env bash
# Runs every automated check: backend tests and lint, frontend tests, type check and build.
# Usage, from the project folder:  bash scripts/check.sh
# Needs backend/.venv (see README "Backend") and frontend/node_modules (npm install).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [ -x "$ROOT/backend/.venv/bin/python" ]; then
  PY="$ROOT/backend/.venv/bin/python"
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PY="$ROOT/.venv/bin/python"
else
  echo "No virtual environment found in backend/.venv. Create it first (see README)." >&2
  exit 1
fi

echo "== Backend tests"
(cd "$ROOT/backend" && "$PY" -m pytest)
echo "== Backend lint and format"
(cd "$ROOT/backend" && "$PY" -m ruff check . && "$PY" -m ruff format --check .)

if [ ! -d "$ROOT/frontend/node_modules" ]; then
  echo "frontend/node_modules is missing. Run: cd frontend && npm install" >&2
  exit 1
fi
echo "== Frontend tests"
(cd "$ROOT/frontend" && npm test --silent)
echo "== Frontend type check"
(cd "$ROOT/frontend" && npm run --silent typecheck)
echo "== Frontend build"
(cd "$ROOT/frontend" && npm run --silent build)

echo "All checks passed."
