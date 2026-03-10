"""
OmniControl — PC Agent (agent.py)
==================================
Runs on the PC. Does two things in parallel:
  1. Command Listener  – watches Firebase for mouse/keyboard/system commands
  2. Screen Streamer   – captures screen, compresses, uploads to Firebase Storage

Requirements:
  pip install firebase-admin pyautogui mss opencv-python psutil pywebview Pillow

Setup:
  1. Create a Firebase project at https://console.firebase.google.com
  2. Generate a service account key (Project Settings → Service Accounts → Generate new key)
  3. Save it as serviceAccountKey.json in the same folder as this file
  4. Set FIREBASE_DB_URL and STORAGE_BUCKET below
"""

import os
import sys
import time
import json
import base64
import socket
import threading
import tempfile
import io
from datetime import datetime

import cv2
import mss
import mss.tools
import numpy as np
import psutil
import pyautogui
from PIL import Image
import firebase_admin
from firebase_admin import credentials, db, storage

# ─── Configuration ────────────────────────────────────────────────────────────

FIREBASE_DB_URL     = "https://YOUR-PROJECT-ID-default-rtdb.firebaseio.com"
STORAGE_BUCKET      = "YOUR-PROJECT-ID.appspot.com"
SERVICE_ACCOUNT_KEY = "serviceAccountKey.json"

# The user ID comes from Firebase Auth on the Android side.
# For testing, use a fixed string like "test_user_001"
USER_ID             = "test_user_001"

# Screen streaming settings
STREAM_INTERVAL_SEC = 0.3   # Capture every 300ms (~3 FPS)
JPEG_QUALITY        = 40    # Lower = faster upload, lower quality
CHANGE_THRESHOLD    = 0.005 # Only upload if >0.5% of pixels changed

# PyAutoGUI safety
pyautogui.FAILSAFE = True   # Move mouse to corner to abort

# ─── Firebase Init ────────────────────────────────────────────────────────────

def init_firebase():
    cred = credentials.Certificate(SERVICE_ACCOUNT_KEY)
    firebase_admin.initialize_app(cred, {
        'databaseURL': FIREBASE_DB_URL,
        'storageBucket': STORAGE_BUCKET,
    })
    print("[OmniControl] Firebase initialized.")

# ─── Paths in the Realtime DB ────────────────────────────────────────────────

def commands_ref():
    return db.reference(f"users/{USER_ID}/commands")

def telemetry_ref():
    return db.reference(f"users/{USER_ID}/telemetry")

# ─── Command Execution ────────────────────────────────────────────────────────

last_mouse_x = 0
last_mouse_y = 0

def execute_command(data: dict):
    """
    Receives the commands node snapshot and executes the appropriate action.
    data keys: mouse_x, mouse_y, click, keyboard, system
    """
    global last_mouse_x, last_mouse_y

    try:
        # Mouse movement
        mx = int(data.get("mouse_x", 0))
        my = int(data.get("mouse_y", 0))
        if mx != last_mouse_x or my != last_mouse_y:
            pyautogui.moveTo(mx, my, duration=0.05)
            last_mouse_x, last_mouse_y = mx, my
            notify_ui("mouse_move", x=mx, y=my)

        # Click
        click = data.get("click", "none")
        if click != "none":
            if click == "left":
                pyautogui.click()
            elif click == "right":
                pyautogui.rightClick()
            elif click == "double":
                pyautogui.doubleClick()
            # Reset click in Firebase so it doesn't repeat
            commands_ref().update({"click": "none"})
            notify_ui("click", button=click)

        # Keyboard
        keyboard_text = data.get("keyboard", "")
        if keyboard_text:
            pyautogui.typewrite(keyboard_text, interval=0.03)
            # Reset keyboard field
            commands_ref().update({"keyboard": ""})
            notify_ui("keyboard", text=keyboard_text)

        # System commands
        system_cmd = data.get("system", "none")
        if system_cmd != "none":
            execute_system_command(system_cmd)
            commands_ref().update({"system": "none"})

    except Exception as e:
        print(f"[Error] execute_command: {e}")


def execute_system_command(cmd: str):
    notify_ui("system", action=cmd)
    if cmd == "shutdown":
        if sys.platform == "win32":
            os.system("shutdown /s /t 1")
        else:
            os.system("sudo shutdown -h now")
    elif cmd == "sleep":
        if sys.platform == "win32":
            os.system("rundll32.exe powrprof.dll,SetSuspendState 0,1,0")
        else:
            os.system("systemctl suspend")
    elif cmd == "mute":
        if sys.platform == "win32":
            # Toggle mute using nircmd (install separately) or pycaw
            os.system("nircmd mutesysvolume 2")
        # macOS / Linux equivalents can be added here

# ─── UI Bridge (for pywebview) ────────────────────────────────────────────────

_webview_window = None  # set by main() after window creation

def notify_ui(event_type: str, **kwargs):
    """Push event to the HTML dashboard via pywebview's JS bridge."""
    kwargs['type'] = event_type
    payload = json.dumps(kwargs)
    if _webview_window:
        _webview_window.evaluate_js(f"window.updateCommand({payload})")


def push_telemetry_to_ui(data: dict):
    payload = json.dumps(data)
    if _webview_window:
        _webview_window.evaluate_js(f"window.updateTelemetry({payload})")

# ─── Command Listener Thread ─────────────────────────────────────────────────

def command_listener():
    """
    Polls the Firebase commands node every 100ms.
    (For lower latency, replace with db.reference.listen() — Firebase streaming)
    """
    print("[OmniControl] Command listener started.")
    ref = commands_ref()
    last_snapshot = {}

    while True:
        try:
            snapshot = ref.get()
            if snapshot and snapshot != last_snapshot:
                execute_command(snapshot)
                last_snapshot = dict(snapshot)
        except Exception as e:
            print(f"[Error] command_listener: {e}")
        time.sleep(0.1)


# ─── Screen Streamer Thread ───────────────────────────────────────────────────

def capture_and_compress() -> bytes | None:
    """Grab the full screen and compress to JPEG bytes."""
    with mss.mss() as sct:
        monitor = sct.monitors[1]  # Primary monitor
        img = sct.grab(monitor)
        # Convert to numpy array (BGRA → BGR)
        frame = np.array(img)[:, :, :3]
        # Compress
        encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), JPEG_QUALITY]
        _, buffer = cv2.imencode('.jpg', frame, encode_param)
        return buffer.tobytes()


def frames_differ(prev_bytes: bytes, curr_bytes: bytes) -> bool:
    """Returns True if the two JPEG frames differ significantly."""
    if prev_bytes is None:
        return True
    prev = np.frombuffer(prev_bytes, np.uint8)
    curr = np.frombuffer(curr_bytes, np.uint8)
    # Quick size-normalised mean diff
    min_len = min(len(prev), len(curr))
    diff = np.mean(np.abs(prev[:min_len].astype(int) - curr[:min_len].astype(int)))
    return diff > (CHANGE_THRESHOLD * 255)


def screen_streamer():
    """Continuously captures the screen and uploads to Firebase Storage."""
    print("[OmniControl] Screen streamer started.")
    bucket = storage.bucket()
    prev_frame = None

    while True:
        try:
            t0 = time.time()
            frame_bytes = capture_and_compress()

            if frames_differ(prev_frame, frame_bytes):
                # Upload to Firebase Storage
                filename = f"screens/{USER_ID}/latest.jpg"
                blob = bucket.blob(filename)
                blob.upload_from_string(frame_bytes, content_type='image/jpeg')
                blob.make_public()
                url = blob.public_url

                # Update the URL in Realtime DB
                telemetry_ref().update({"screen_url": url})
                prev_frame = frame_bytes

            elapsed = time.time() - t0
            sleep_time = max(0, STREAM_INTERVAL_SEC - elapsed)
            time.sleep(sleep_time)

        except Exception as e:
            print(f"[Error] screen_streamer: {e}")
            time.sleep(1)


# ─── Telemetry Thread ────────────────────────────────────────────────────────

def telemetry_reporter():
    """Reports CPU, RAM, and online status to Firebase every 2s."""
    print("[OmniControl] Telemetry reporter started.")
    hostname = socket.gethostname()

    while True:
        try:
            cpu = psutil.cpu_percent(interval=1)
            ram = psutil.virtual_memory().percent
            t0 = time.time()

            data = {
                "cpu_usage": cpu,
                "ram_usage": ram,
                "is_online": True,
                "host": hostname,
                "timestamp": int(time.time()),
            }
            telemetry_ref().update(data)

            # Also push to the local UI
            latency_ms = int((time.time() - t0) * 1000)
            push_telemetry_to_ui({
                "cpu": cpu,
                "ram": ram,
                "latency": latency_ms,
                "is_online": True,
                "host": hostname,
            })

        except Exception as e:
            print(f"[Error] telemetry_reporter: {e}")

        time.sleep(2)


# ─── PyWebView API (Python methods callable from JS) ─────────────────────────

class AgentAPI:
    def disconnect(self):
        """Called from the dashboard's Disconnect button."""
        try:
            telemetry_ref().update({"is_online": False})
        except Exception:
            pass
        print("[OmniControl] Disconnecting...")
        sys.exit(0)

    def get_status(self):
        return {"online": True, "user": USER_ID}


# ─── Main ────────────────────────────────────────────────────────────────────

def start_background_threads():
    threads = [
        threading.Thread(target=command_listener, daemon=True),
        threading.Thread(target=screen_streamer, daemon=True),
        threading.Thread(target=telemetry_reporter, daemon=True),
    ]
    for t in threads:
        t.start()
    print("[OmniControl] All background threads running.")


def main():
    global _webview_window

    print("╔══════════════════════════════╗")
    print("║   OmniControl PC Agent v1.0  ║")
    print("╚══════════════════════════════╝")

    # 1. Firebase
    init_firebase()

    # 2. Mark online
    telemetry_ref().update({"is_online": True})

    # 3. Start background workers
    start_background_threads()

    # 4. Launch PyWebView dashboard
    try:
        import webview

        api = AgentAPI()
        _webview_window = webview.create_window(
            title="OmniControl — PC Agent",
            url=os.path.join(os.path.dirname(__file__), "omnicontrol_dashboard.html"),
            js_api=api,
            width=1100,
            height=680,
            min_size=(800, 500),
            background_color="#080c14",
        )
        webview.start(debug=False)

    except ImportError:
        print("[Warning] pywebview not installed. Running in headless mode.")
        print("[OmniControl] Agent running. Press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            telemetry_ref().update({"is_online": False})
            print("\n[OmniControl] Stopped.")


if __name__ == "__main__":
    main()
