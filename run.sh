#!/usr/bin/env bash
# Starts the dashboard on http://127.0.0.1:8000 (change the port with PORT=xxxx ./run.sh)
# With --backfill 2026-12-01 it also imports the history from that day; if the dashboard is already running, that one does the import.
# With --admin NAME it creates an administrator, or resets their password and removes 2FA: it also works while the dashboard is running.
source "$(dirname "$0")/_venv.sh"
if [ "${1:-}" = --admin ] && [ $# -eq 2 ]; then
  PYTHONPATH=backend exec .venv/bin/python -m scripts.admin "$2"
fi
if [ $# -gt 0 ]; then
  if [ $# -ne 2 ] || [ "$1" != --backfill ] || ! .venv/bin/python -c 'import datetime, sys; datetime.date.fromisoformat(sys.argv[1])' "$2" 2>/dev/null; then
    echo "Usage: ./run.sh [--backfill YYYY-MM-DD | --admin NAME]"
    exit 2
  fi
  export BACKFILL_FROM="$2"
fi
if (exec 3<>"/dev/tcp/127.0.0.1/${PORT:-8000}") 2>/dev/null; then
  if [ -n "${BACKFILL_FROM:-}" ]; then
    PYTHONPATH=backend exec .venv/bin/python -m scripts.follow_backfill "$BACKFILL_FROM" "${PORT:-8000}"
  fi
  echo "Port ${PORT:-8000} is already in use: the dashboard is probably already running, open http://127.0.0.1:${PORT:-8000}"
  exit 1
fi
if [ ! -f .env ]; then
  echo "No .env file: on the first start, enter the domain and API key from the page, in Settings."
fi
source ./_ui.sh
if [ -t 1 ]; then  # only in a terminal
  version="$(PYTHONPATH=backend .venv/bin/python -c 'import app; print(app.VERSION)')"
  printf '\n  \033[34m▁▃▅▃\033[0m  \033[1mSupport Tide\033[0m %s\n  \033[34m────  SERVER\033[0m · http://127.0.0.1:%s\n\n' "$version" "${PORT:-8000}"
fi
# No proxy in front: X-Forwarded-For must not be trusted, or making it up would be enough to get around the limit on sign-in attempts
# The last line is the same as in the Dockerfile: app/connections.py closes the connections of whoever keeps them open without using them
exec .venv/bin/python -m uvicorn --no-proxy-headers --app-dir backend app.main:app --host "${BIND_HOST:-127.0.0.1}" --port "${PORT:-8000}" \
  --http app.connections:Protocol --ws none --no-server-header --timeout-graceful-shutdown 1
