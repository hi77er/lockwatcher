#!/bin/bash
# Double-clickable launcher for start_lockapp.sh
# Place this file alongside start_lockapp.sh and double-click it in Finder to run
# the lockapp server in Terminal.

DIR="$(cd "$(dirname "$0")" && pwd)"

if [ -x "$DIR/start_lockapp.sh" ]; then
  "$DIR/start_lockapp.sh"
else
  echo "Making start_lockapp.sh executable and running it"
  chmod +x "$DIR/start_lockapp.sh" 2>/dev/null || true
  "$DIR/start_lockapp.sh"
fi

echo
read -n 1 -s -r -p "Press any key to close this window..."
