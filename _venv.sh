# Included by the other scripts: prepares the local virtualenv ./.venv (nothing is installed globally).
set -euo pipefail
cd "$(dirname "$0")"
# Turns on the hooks that block .env files, without touching a core.hooksPath already chosen by the user.
if [ -e .git ] && ! git config core.hooksPath >/dev/null 2>&1; then
  git config core.hooksPath .githooks || echo "WARNING: the hooks that block .env files are not active."
fi
PY="${PYTHON:-python3}"
# a virtualenv only works with one Python version: if it changes (e.g. a new container) it is created again.
# Also if it has no pip: this is what a failed attempt without python3-venv leaves behind
if [ ! -x .venv/bin/pip ] || [ ! -d ".venv/lib/$("$PY" -c 'import sys; print("python%d.%d" % sys.version_info[:2])')" ]; then
  echo "Creating the local virtual environment in ./.venv ..."
  "$PY" -m venv --clear .venv
fi
if [ ! -f .venv/.deps-installed ] || [ -n "$(find backend/requirements*.txt -newer .venv/.deps-installed)" ]; then
  echo "Installing the dependencies in the local virtualenv ..."
  .venv/bin/python -m pip install --quiet --require-hashes -r backend/requirements-dev.txt
  touch .venv/.deps-installed
fi
if [ -z "${DB_PATH:-}" ]; then  # otherwise the data is elsewhere, as in the Dev Container
  mkdir -p data
  chmod 700 data  # private data: other users of the computer must not read it
fi
[ ! -f .env ] || chmod 600 .env  # it may contain the API key
