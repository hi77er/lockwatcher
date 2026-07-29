#!/bin/bash
# start_lockapp.sh
# Starts the local LockWatcher Flask app from the repository.
#
# Usage:
# 1) Make executable: chmod +x ~/Documents/source/trespasser/start_lockapp.sh
# 2) Run it: ./start_lockapp.sh
#
# The script prefers the repository .venv Python interpreter if present.

set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_PYTHON="$DIR/.venv/bin/python"

if [ -x "$REPO_PYTHON" ]; then
  PYTHON="$REPO_PYTHON"
else
  PYTHON="$(command -v python3 || true)"
  if [ -z "$PYTHON" ]; then
    echo "Error: python3 not found in PATH and no .venv interpreter is available."
    exit 1
  fi
fi

cd "$DIR/lockapp"
echo "Starting LockWatcher using $PYTHON in $PWD"
exec "$PYTHON" app.py
