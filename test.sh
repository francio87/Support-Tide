#!/usr/bin/env bash
source "$(dirname "$0")/_venv.sh"
venv="$PWD/.venv"  # absolute path: with ../.venv Python prints a warning
cd backend
exec "$venv/bin/python" -m pytest -q "$@"
