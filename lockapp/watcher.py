"""
watcher.py

Pynput-based global input watcher for macOS.
Listens for keyboard and mouse events system-wide. On the first qualifying
input event when armed, it stops listening and triggers the system lock
using the best available macOS lock mechanism.

Notes:
- Requires macOS (Darwin). Will raise a clear error on other OSes.
- Requires Input Monitoring permission for the Python process to observe
  global input events. Also Accessibility permission is required to allow
  AppleScript to simulate the lock keystroke.

This module exposes a Watcher singleton with simple arm()/disarm()/status()
APIs for interop with a local Flask app at 127.0.0.1.

Security note: the HTTP endpoints are bound to localhost only and carry no
authentication; this is acceptable for a local-only tool but the assumption
is documented in the README.
"""

import sys
import platform
import threading
import subprocess
import logging
import shutil
import atexit
import signal
import os
from pathlib import Path
from datetime import datetime
from typing import Optional

try:
    from pynput import keyboard, mouse
except Exception as e:
    # Import errors will be surfaced later; keep import error clear.
    keyboard = None
    mouse = None
    _IMPORT_ERROR = e
else:
    _IMPORT_ERROR = None


LOG_FILE = Path(__file__).parent / "lockwatcher.log"

logger = logging.getLogger("lockwatcher")
logger.setLevel(logging.INFO)
handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
handler.setFormatter(formatter)
logger.addHandler(handler)
# Also log to stdout for convenience
stdout_handler = logging.StreamHandler(sys.stdout)
stdout_handler.setFormatter(formatter)
logger.addHandler(stdout_handler)


class PermissionErrorWithAdvice(PermissionError):
    pass


class Watcher:
    def __init__(self):
        if platform.system() != "Darwin":
            raise RuntimeError("This watcher only runs on macOS (Darwin).")

        if _IMPORT_ERROR is not None:
            raise RuntimeError(
                f"Failed to import pynput: {_IMPORT_ERROR}. Please install dependencies from requirements.txt."
            )

        self._keyboard_listener: Optional[keyboard.Listener] = None
        self._mouse_listener: Optional[mouse.Listener] = None
        self._lock = threading.RLock()
        self._armed = False
        self._last_event_ts: Optional[datetime] = None
        # Track currently pressed modifier keys to detect combos like Cmd+Tab
        self._pressed_modifiers: set[str] = set()

        # Countdown/suppression state
        self._countdown_active = False
        self._countdown_remaining = 0
        self._countdown_thread: Optional[threading.Thread] = None
        # When set, this background image should be used by the web UI
        self._background_override: Optional[str] = None
        # Keep a reference to the suppression keyboard listener while countdown runs
        self._suppress_keyboard_listener: Optional[keyboard.Listener] = None

        # Ensure listeners are stopped on process exit. Register atexit and common
        # termination signals so the suppression keyboard listener is cleaned up if
        # the Python process exits or is asked to terminate.
        try:
            atexit.register(self._stop_listeners_locked)
        except Exception:
            logger.exception("Failed to register atexit cleanup for listeners")

        def _signal_handler(signum, frame):
            logger.info("Signal %s received — stopping listeners before exit", signum)
            try:
                self._stop_listeners_locked()
            except Exception:
                logger.exception("Error while stopping listeners during signal handling")
            # Restore default handler and re-raise the signal to let the process die normally
            try:
                signal.signal(signum, signal.SIG_DFL)
                os.kill(os.getpid(), signum)
            except Exception:
                # If re-raising fails, exit gracefully
                try:
                    sys.exit(0)
                except Exception:
                    pass

        for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            try:
                signal.signal(s, _signal_handler)
            except Exception:
                # Some signals may not be available or may be already handled; ignore
                pass

    def _log_event(self, event_type: str):
        ts = datetime.now()
        self._last_event_ts = ts
        msg = f"Input detected: {event_type}"
        logger.info(msg)

    def _trigger_lock(self, event_type: str):
        """Stop listeners and run the lock command."""
        logger.info(f"Triggering lock due to: {event_type}")

        # Before attempting lock, check whether macOS is configured to require a password
        # immediately after sleep/screensaver. If not, log a warning (cannot force this setting).
        def _read_screen_lock_settings():
            try:
                p1 = subprocess.run(["/usr/bin/defaults", "read", "com.apple.screensaver", "askForPassword"], capture_output=True, text=True)
                p2 = subprocess.run(["/usr/bin/defaults", "read", "com.apple.screensaver", "askForPasswordDelay"], capture_output=True, text=True)
                p3 = subprocess.run(["/usr/bin/defaults", "-currentHost", "read", "com.apple.screensaver", "askForPassword"], capture_output=True, text=True)
                p4 = subprocess.run(["/usr/bin/defaults", "-currentHost", "read", "com.apple.screensaver", "askForPasswordDelay"], capture_output=True, text=True)
                return (
                    p1.stdout.strip(),
                    p2.stdout.strip(),
                    p3.stdout.strip(),
                    p4.stdout.strip(),
                )
            except Exception:
                return (None, None, None, None)

        try:
            ask, delay, ask_cur, delay_cur = _read_screen_lock_settings()
            logger.info(
                "Lock setting: askForPassword=%s askForPasswordDelay=%s; currentHost askForPassword=%s askForPasswordDelay=%s",
                ask,
                delay,
                ask_cur,
                delay_cur,
            )

            def _value_ok(value, is_delay=False):
                if value is None or value == "":
                    return False
                try:
                    val = int(value)
                except Exception:
                    return False
                return val == 0 if is_delay else val == 1

            standard_ok = _value_ok(ask) and _value_ok(delay, is_delay=True)
            currenthost_ok = _value_ok(ask_cur) and _value_ok(delay_cur, is_delay=True)

            if not (standard_ok and currenthost_ok):
                logger.warning(
                    "macOS is not fully configured to require a password immediately after sleep/screensaver. Attempting to set both standard and currentHost values now."
                )
                try:
                    subprocess.run(["/usr/bin/defaults", "write", "com.apple.screensaver", "askForPassword", "-int", "1"], check=True, capture_output=True, text=True)
                    subprocess.run(["/usr/bin/defaults", "write", "com.apple.screensaver", "askForPasswordDelay", "-int", "0"], check=True, capture_output=True, text=True)
                    subprocess.run(["/usr/bin/defaults", "-currentHost", "write", "com.apple.screensaver", "askForPassword", "-int", "1"], check=True, capture_output=True, text=True)
                    subprocess.run(["/usr/bin/defaults", "-currentHost", "write", "com.apple.screensaver", "askForPasswordDelay", "-int", "0"], check=True, capture_output=True, text=True)
                    try:
                        subprocess.run(["/usr/bin/killall", "cfprefsd"], check=False)
                    except Exception:
                        pass
                    ask, delay, ask_cur, delay_cur = _read_screen_lock_settings()
                    logger.info(
                        "After write: askForPassword=%s askForPasswordDelay=%s; currentHost askForPassword=%s askForPasswordDelay=%s",
                        ask,
                        delay,
                        ask_cur,
                        delay_cur,
                    )
                except Exception:
                    logger.exception("Failed to set macOS screensaver password settings automatically")
        except Exception:
            logger.exception("Could not read macOS screensaver password settings")

        screensaver = Path("/System/Library/CoreServices/ScreenSaverEngine.app")
        if not screensaver.exists():
            raise PermissionErrorWithAdvice(
                "Unable to trigger lock because ScreenSaverEngine.app is unavailable."
            )

        logger.info("Attempting ScreenSaverEngine lock via open.")
        try:
            subprocess.run(["/usr/bin/open", "-a", str(screensaver)], check=True, capture_output=True, text=True)
            logger.info("ScreenSaverEngine opened")
            return
        except subprocess.CalledProcessError as e:
            logger.error(
                "ScreenSaverEngine command failed %s: stdout=%r stderr=%r",
                e.returncode,
                e.stdout,
                e.stderr,
            )
        except Exception:
            logger.exception("Failed to start ScreenSaverEngine for lock.")

        raise PermissionErrorWithAdvice(
            "Unable to trigger lock through ScreenSaverEngine. Ensure this app has the necessary permissions and that the screensaver can start."
        )

    def _handle_event(self, event_type: str):
        with self._lock:
            if not self._armed:
                # Ignore if not armed
                return
            # Log event and disarm (we'll start countdown/lock flow)
            self._log_event(event_type)
            # Stop the normal listeners (mouse stays running) before countdown
            try:
                # Stop keyboard listener only; keep mouse listener so movements are still detected
                if self._keyboard_listener is not None:
                    self._keyboard_listener.stop()
                self._keyboard_listener = None
            except Exception:
                pass
            self._armed = False
            # Start countdown/suppression flow
            self._start_countdown(event_type)

    def _start_countdown(self, event_type: str):
        """Begin the countdown, show background override and suppress keyboard.

        This runs a short-lived suppression keyboard listener and a background
        thread that will re-enable the keyboard and then trigger the lock.
        """
        with self._lock:
            if self._countdown_active:
                return
            self._countdown_active = True
            self._countdown_remaining = 30
            self._background_override = 'image2.jpg'
            logger.info("Countdown started: {self._countdown_remaining}s (background set to image2.jpg) due to: %s", event_type)

            # Start a suppressing keyboard listener so keys are dropped during countdown
            try:
                self._suppress_keyboard_listener = keyboard.Listener(on_press=lambda k: None, suppress=True)
                self._suppress_keyboard_listener.start()
                logger.info("Suppressing keyboard listener started")
            except Exception:
                logger.exception('Failed to start suppressing keyboard listener')
                self._suppress_keyboard_listener = None

            # Start countdown thread
            def _countdown():
                try:
                    while True:
                        with self._lock:
                            rem = self._countdown_remaining
                        if rem <= 0:
                            break
                        # wait 1 second
                        threading.Event().wait(1)
                        with self._lock:
                            self._countdown_remaining = max(0, self._countdown_remaining - 1)
                        logger.debug("Countdown tick: %s seconds remaining", rem - 1)

                    logger.info("Countdown finished — triggering lock immediately")

                    # Trigger the lock immediately (do NOT wait) so the system lock attempt occurs
                    # as close to the 0 moment as possible. Do NOT change the background before locking.
                    try:
                        self._trigger_lock(event_type)
                    except PermissionErrorWithAdvice as e:
                        logger.error("PermissionError while attempting to lock: %s", e)
                    except Exception:
                        logger.exception("Unexpected error while attempting to trigger lock")

                    # After attempting lock, restore UI state: set normal background and clear countdown
                    with self._lock:
                        self._background_override = 'image.png'
                        self._countdown_active = False
                        self._countdown_thread = None
                        if self._suppress_keyboard_listener:
                            try:
                                self._suppress_keyboard_listener.stop()
                            except Exception:
                                logger.exception("Error stopping suppressing keyboard listener after lock attempt")
                            self._suppress_keyboard_listener = None
                        if self._mouse_listener is not None:
                            try:
                                self._mouse_listener.stop()
                            except Exception:
                                logger.exception("Error stopping mouse listener after lock attempt")
                            self._mouse_listener = None
                except Exception:
                    logger.exception('Error in countdown thread')
                    with self._lock:
                        self._countdown_active = False
                        self._background_override = None
                        if self._suppress_keyboard_listener:
                            try:
                                self._suppress_keyboard_listener.stop()
                            except Exception:
                                pass
                            self._suppress_keyboard_listener = None

            t = threading.Thread(target=_countdown, daemon=True)
            self._countdown_thread = t
            t.start()

    # pynput callbacks
    def _on_key_press(self, key):
        """Handle key press events and detect modifier combos like Cmd+Tab.

        Only non-modifier keys or specific combos trigger the watcher's event.
        Modifier press/release state is tracked to allow detection of combos.
        """
        try:
            # Log key for diagnostics
            logger.debug("Key press received: %r (modifiers=%s)", key, list(self._pressed_modifiers))
            # Update modifier state
            if key in (
                keyboard.Key.cmd,
                keyboard.Key.cmd_l,
                keyboard.Key.cmd_r,
            ): 
                self._pressed_modifiers.add("cmd")
            elif key in (
                keyboard.Key.shift,
                keyboard.Key.shift_l,
                keyboard.Key.shift_r,
            ):
                self._pressed_modifiers.add("shift")
            elif key in (
                keyboard.Key.ctrl,
                keyboard.Key.ctrl_l,
                keyboard.Key.ctrl_r,
            ):
                self._pressed_modifiers.add("ctrl")
            elif key in (
                keyboard.Key.alt,
                keyboard.Key.alt_l,
                keyboard.Key.alt_r,
                keyboard.Key.alt_gr,
            ):
                self._pressed_modifiers.add("alt")
        except Exception:
            # If key doesn't compare as expected, ignore modifier tracking error
            logger.exception("Error tracking modifier state on key press")

        # If Cmd+Tab pressed, handle as a qualifying event
        try:
            if key == keyboard.Key.tab and "cmd" in self._pressed_modifiers:
                logger.info("Detected Cmd+Tab (key_cmd_tab)")
                self._handle_event("key_cmd_tab")
                return
        except Exception:
            logger.exception("Error detecting Cmd+Tab")

        # Treat any key press (including modifier-only) as a qualifying event.
        # This ensures pressing Cmd, Ctrl, Option alone will trigger the lock.
        try:
            logger.info("Detected key press event, triggering handler")
            self._handle_event("key")
        except Exception:
            logger.exception("Error handling key press event")

    def _on_key_release(self, key):
        """Track modifier key releases to maintain accurate combo detection."""
        try:
            logger.debug("Key release received: %r", key)
            if key in (
                keyboard.Key.cmd,
                keyboard.Key.cmd_l,
                keyboard.Key.cmd_r,
            ):
                self._pressed_modifiers.discard("cmd")
            elif key in (
                keyboard.Key.shift,
                keyboard.Key.shift_l,
                keyboard.Key.shift_r,
            ):
                self._pressed_modifiers.discard("shift")
            elif key in (
                keyboard.Key.ctrl,
                keyboard.Key.ctrl_l,
                keyboard.Key.ctrl_r,
            ):
                self._pressed_modifiers.discard("ctrl")
            elif key in (
                keyboard.Key.alt,
                keyboard.Key.alt_l,
                keyboard.Key.alt_r,
                keyboard.Key.alt_gr,
            ):
                self._pressed_modifiers.discard("alt")
        except Exception:
            logger.exception("Error tracking modifier state on key release")

        # Additionally, treat modifier release as input to trigger when needed
        try:
            if self._armed:
                logger.debug("Modifier release while armed — triggering key event handler")
                self._handle_event("key")
        except Exception:
            logger.exception("Error handling key release event")

    def _on_move(self, x, y):
        # Movement counts as input
        self._handle_event("mouse_move")

    def _on_click(self, x, y, button, pressed):
        # Consider clicks (pressed) as qualifying events
        if pressed:
            self._handle_event("mouse_click")

    def _on_scroll(self, x, y, dx, dy):
        self._handle_event("scroll")

    def _start_listeners_locked(self):
        # Start keyboard and mouse listeners in non-blocking mode. Start any missing
        # listener (keyboard or mouse) rather than returning early if one already exists.
        try:
            # Listen to both key presses and key releases so special macOS combinations
            # like Cmd+Tab are captured even if the press event is not delivered consistently.
            if self._keyboard_listener is None:
                self._keyboard_listener = keyboard.Listener(
                    on_press=self._on_key_press,
                    on_release=self._on_key_release,
                )
            if self._mouse_listener is None:
                self._mouse_listener = mouse.Listener(
                    on_move=self._on_move, on_click=self._on_click, on_scroll=self._on_scroll
                )

            # Start any listeners that are not yet running — these spawn background threads
            if self._keyboard_listener is not None:
                try:
                    self._keyboard_listener.start()
                except Exception:
                    logger.exception("Failed to start keyboard listener")
                    # Ensure we don't leave a half-configured state
                    try:
                        self._keyboard_listener.stop()
                    except Exception:
                        pass
                    self._keyboard_listener = None
                    raise
            if self._mouse_listener is not None:
                try:
                    self._mouse_listener.start()
                except Exception:
                    logger.exception("Failed to start mouse listener")
                    try:
                        self._mouse_listener.stop()
                    except Exception:
                        pass
                    self._mouse_listener = None
                    raise
        except Exception as e:
            # Likely permission problem (Input Monitoring)
            logger.exception("Failed to start input listeners. Input Monitoring permission may be missing.")
            # Clean up any partial listeners
            try:
                if self._keyboard_listener:
                    self._keyboard_listener.stop()
            except Exception:
                pass
            try:
                if self._mouse_listener:
                    self._mouse_listener.stop()
            except Exception:
                pass
            self._keyboard_listener = None
            self._mouse_listener = None
            raise PermissionErrorWithAdvice(
                "Failed to start global input listeners. Ensure the Python interpreter has 'Input Monitoring' permission in System Settings → Privacy & Security → Input Monitoring."
            ) from e

    def _stop_listeners_locked(self):
        # Stop and join listeners if present
        if self._keyboard_listener is not None:
            try:
                self._keyboard_listener.stop()
            except Exception:
                logger.exception("Error stopping keyboard listener")
            self._keyboard_listener = None
        if self._suppress_keyboard_listener is not None:
            try:
                self._suppress_keyboard_listener.stop()
            except Exception:
                logger.exception("Error stopping suppress keyboard listener")
            self._suppress_keyboard_listener = None
        if self._mouse_listener is not None:
            try:
                self._mouse_listener.stop()
            except Exception:
                logger.exception("Error stopping mouse listener")
            self._mouse_listener = None

    # Public API
    def arm(self):
        """Arm the watcher: start listening for a single input event.

        Raises PermissionErrorWithAdvice if Input Monitoring is not granted.
        """
        with self._lock:
            if self._armed:
                return {"status": "already_armed"}
            # Reset last event? Keep history; only change armed flag
            self._start_listeners_locked()
            self._armed = True
            logger.info("Watcher armed — watching for input.")
        return {"status": "armed"}

    def disarm(self):
        with self._lock:
            if not self._armed:
                return {"status": "already_disarmed"}
            self._stop_listeners_locked()
            self._armed = False
            logger.info("Watcher disarmed by request.")
        return {"status": "disarmed"}

    def status(self):
        with self._lock:
            # Check whether macOS requires password immediately after screensaver/sleep
            needs_password_immediately = None
            try:
                p1 = subprocess.run(["/usr/bin/defaults", "read", "com.apple.screensaver", "askForPassword"], capture_output=True, text=True)
                p2 = subprocess.run(["/usr/bin/defaults", "read", "com.apple.screensaver", "askForPasswordDelay"], capture_output=True, text=True)
                ask = p1.stdout.strip()
                delay = p2.stdout.strip()
                try:
                    ask_val = int(ask)
                    delay_val = int(delay) if delay else 0
                    needs_password_immediately = (ask_val == 1 and delay_val == 0)
                except Exception:
                    needs_password_immediately = None
            except Exception:
                needs_password_immediately = None

            return {
                "armed": bool(self._armed),
                "last_event": self._last_event_ts.isoformat() if self._last_event_ts else None,
                "countdown_active": bool(self._countdown_active),
                "countdown_remaining": int(self._countdown_remaining or 0),
                "background_override": self._background_override,
                "needs_password_immediately": needs_password_immediately,
            }


# Singleton instance usable by app.py
_watcher = None


def get_watcher():
    global _watcher
    if _watcher is None:
        _watcher = Watcher()
    return _watcher


if __name__ == "__main__":
    # Allow running the watcher alone for manual testing (non-HTTP mode)
    w = get_watcher()
    print("Starting watcher in manual mode. Arm it with keyboard input or call arm()/disarm() from a client.")
    try:
        w.arm()
        # Block the main thread while listeners run in background threads
        while True:
            threading.Event().wait(1)
    except KeyboardInterrupt:
        print("Exiting")
        try:
            w.disarm()
        except Exception:
            pass
