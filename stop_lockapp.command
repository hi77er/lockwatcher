#!/bin/bash
# Double-clickable launcher for stop_lockapp.sh
# Place this file alongside stop_lockapp.sh and double-click it in Finder to run
# the panic script in Terminal.

# Resolve directory containing this script
DIR="$(cd "$(dirname "$0")" && pwd)"

# Ensure the main script is executable
if [ -x "$DIR/stop_lockapp.sh" ]; then
  "$DIR/stop_lockapp.sh"
else
  echo "Making stop_lockapp.sh executable and running it"
  chmod +x "$DIR/stop_lockapp.sh" 2>/dev/null || true
  "$DIR/stop_lockapp.sh"
fi

echo
read -n 1 -s -r -p "Press any key to close this window..."
