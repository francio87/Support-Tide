#!/usr/bin/env bash
source "$(dirname "$0")/_venv.sh"
venv="$PWD/.venv"  # absolute path: with ../.venv Python prints a warning
cd backend
# no cache files in the project folder: what the tests write is in temporary folders
exec env PYTHONDONTWRITEBYTECODE=1 "$venv/bin/python" -m pytest -q -p no:cacheprovider "$@"
