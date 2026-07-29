"""
app.py

Flask app that serves a small frontend status page and provides local
endpoints to arm/disarm the watcher and to query status. Binds to 127.0.0.1
only for security (no external exposure).

Run:
  python app.py

or use the provided launchd plist to auto-start on login (see README.md).
"""

from flask import Flask, jsonify, render_template, request
import sys
import platform
from pathlib import Path

# Ensure macOS
if platform.system() != "Darwin":
    sys.exit("This application is macOS-only. Exiting.")

# Import the watcher and create singleton
from watcher import get_watcher, PermissionErrorWithAdvice

app = Flask(__name__, static_folder="static", template_folder="templates")
# NOTE: All endpoints bind to localhost only. No authentication is provided.
# This is safe for local tools but is documented in README.md.

watcher = get_watcher()


@app.route("/", methods=["GET"])
def index():
    return render_template("index.html")


@app.route("/status", methods=["GET"])
def status():
    try:
        st = watcher.status()
        return jsonify({"ok": True, "status": st})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/arm", methods=["POST"])
def arm():
    try:
        res = watcher.arm()
        return jsonify({"ok": True, "result": res})
    except PermissionErrorWithAdvice as e:
        return jsonify({"ok": False, "error": str(e)}), 403
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


@app.route("/disarm", methods=["POST"])
def disarm():
    try:
        res = watcher.disarm()
        return jsonify({"ok": True, "result": res})
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 500


if __name__ == "__main__":
    # Run only on localhost for safety
    print("Starting lockapp Flask server on http://127.0.0.1:5001")
    app.run(host="127.0.0.1", port=5001, debug=False)
