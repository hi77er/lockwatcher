# LockWatcher

A small macOS-only local app that watches system-wide input and triggers a screen lock after the first qualifying input event once armed.

## Structure

- [lockapp/](lockapp/) contains the Flask app, watcher logic, templates, and example LaunchAgent plist.
- [start_lockapp.sh](start_lockapp.sh) and [stop_lockapp.sh](stop_lockapp.sh) help start and stop the app from the repository root.

## Requirements

- macOS (Darwin)
- Python 3.9+
- See [lockapp/requirements.txt](lockapp/requirements.txt) for Python dependencies
