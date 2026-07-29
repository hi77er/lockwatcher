LockWatcher
===========

A small macOS-only local app to watch system-wide input and lock the screen
on the first qualifying input event after being armed.

Structure
---------
lockapp/
  app.py              # Flask app: serves page + /status, /arm, /disarm
  watcher.py          # pynput-based background listener + lock trigger
  templates/index.html# status page
  static/image.jpg    # placeholder image slot
  requirements.txt
  README.md
  com.user.lockwatcher.plist   # example LaunchAgent plist

Requirements
------------
- macOS (Darwin) only
- Python 3.9+
- Dependencies: listed in requirements.txt (flask, pynput)

Install
-------
1. (Optional) Create and activate a venv:
   python3 -m venv .venv
   source .venv/bin/activate

2. Install dependencies:
   pip install -r requirements.txt

Permissions (very important)
---------------------------
This app requires two permissions in System Settings → Privacy & Security:

1) Input Monitoring — allows the Python process to observe system-wide
   keyboard and mouse events. Add the Python interpreter you will run
   (e.g., /usr/bin/python3 or your venv python) to Input Monitoring.

2) Accessibility — allows automation and system services to trigger the
   lock action. Add Terminal (or the Python interpreter) to Accessibility.

To add permissions:
- Open System Settings -> Privacy & Security
- Scroll to "Input Monitoring" and add your Python interpreter (click +)
- Also open "Accessibility" and add the interpreter or Terminal app
- Make sure macOS is configured to require a password immediately after sleep or screen saver.
  Otherwise the screen saver or display sleep may appear without actually locking.
- You may need to restart the Python process (or the app) after granting.

If permissions are missing the app will return a clear error describing
which permission appears to be required.

Running manually
----------------
From the lockapp/ directory:

  python app.py

Then open http://127.0.0.1:5000 in a browser. Use the Arm and Disarm buttons.

Note: The watcher runs in the same process as the Flask app. The watcher
listens in background threads.

LaunchAgent (auto-start on login)
---------------------------------
An example plist is provided as com.user.lockwatcher.plist. To install for
your user:

  cp com.user.lockwatcher.plist ~/Library/LaunchAgents/
  launchctl load ~/Library/LaunchAgents/com.user.lockwatcher.plist

Edit the plist to point to the full path of your Python interpreter and the
absolute path to app.py (or use a wrapper script). The example assumes
~/Documents/source/trespasser/lockapp is the working folder — adjust as needed.

Security notes
--------------
All HTTP endpoints are bound to localhost (127.0.0.1) only and do not expose
any external interface. There is no authentication; this is acceptable for
local tools but be mindful not to expose the machine to untrusted users.

Manual test checklist
---------------------
1. Install requirements and grant Input Monitoring and Accessibility to the
   Python interpreter.
2. Start the app: python app.py
3. Open http://127.0.0.1:5000 and click "Arm".
4. Anywhere on the Mac (outside the browser is fine), press a key or click
   the trackpad. The screen should lock within ~1 second.
5. After the lock triggers, check lockwatcher.log in the lockapp/ folder for
   a timestamped event entry.
6. Return to the computer, open the web UI, and click Arm again to re-arm.

Notes and limitations
---------------------
- The app does not attempt to verify the OS lock succeeded — it merely
  fires the AppleScript to request the lock.
- The watcher logs only the category of input (key, mouse_move, mouse_click,
  scroll) and timestamp, not which key or button was used.

Troubleshooting
---------------
- If the watcher fails to start and reports a permission error, confirm both
  Input Monitoring and Accessibility permissions are granted to the Python
  binary you are running, and restart the app.

Contact
-------
This tool was generated as a local utility. No remote/online services are
used.
