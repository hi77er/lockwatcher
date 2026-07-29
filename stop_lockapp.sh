#!/bin/bash
# stop_lockapp.sh
# Panic script to stop the Trespasser / lockapp Python process(es) and ensure
# any keyboard-suppression listeners are removed.
#
# Usage:
# 1) Make executable: chmod +x ~/Documents/source/trespasser/stop_lockapp.sh
# 2) Run it (double-click in Finder may open in Terminal on macOS, or run from Terminal):
#      ./stop_lockapp.sh
#
# Notes:
# - This script intentionally avoids name-based killall/pkill. It finds matching
#   Python processes, extracts their PIDs and uses kill <PID> (then kill -9 if needed).
# - It looks for common identifiers used by the project (lockapp, app.py, lockwatcher).

set -euo pipefail

echo "Searching for running lockapp/python processes..."

# Find python processes whose command line mentions project identifiers.
# Use a safe grep pattern so the grep process itself isn't matched.
pids=$(ps -axo pid=,command= | grep -i '[p]ython' | grep -iE 'lockapp|app\.py|lockwatcher' | awk '{print $1}' || true)

if [ -z "$pids" ]; then
  echo "No matching lockapp/python processes found. Nothing to stop."
  exit 0
fi

echo "Found process PID(s): $pids"

# First try graceful termination
for pid in $pids; do
  if kill -0 "$pid" 2>/dev/null; then
    echo "Sending SIGTERM to PID $pid"
    kill "$pid" || echo "Failed to send SIGTERM to $pid"
  else
    echo "PID $pid does not appear to be running anymore"
  fi
done

# Allow a short grace period for clean shutdown
sleep 2

# Check which are still alive
still_alive=""
for pid in $pids; do
  if kill -0 "$pid" 2>/dev/null; then
    still_alive="$still_alive $pid"
  fi
done

if [ -n "$still_alive" ]; then
  echo "The following PID(s) are still running:$still_alive"
  echo "Sending SIGKILL to remaining PID(s)"
  for pid in $still_alive; do
    kill -9 "$pid" || echo "Failed to send SIGKILL to $pid"
  done
else
  echo "All matched processes terminated cleanly."
fi

# Final verification
for pid in $pids; do
  if kill -0 "$pid" 2>/dev/null; then
    echo "Warning: PID $pid still exists after attempts to kill it. You may need to reboot."
  fi
done

echo "Done. If a suppression keyboard listener was active it should now be removed (keyboard restored)."
exit 0
