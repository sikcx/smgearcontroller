"""Non-invasive first-run checks for the Gear VR desktop application."""
import importlib.util
import os
import shutil
import sys
from pathlib import Path


def _module_available(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def collect_setup_checks(frame=None):
    """Return readiness checks without starting services or opening hardware."""
    frame = frame if isinstance(frame, dict) else {}
    session = os.environ.get("XDG_SESSION_TYPE", "unknown").lower()
    display = ("Wayland" if os.environ.get("WAYLAND_DISPLAY") else
               "X11" if os.environ.get("DISPLAY") else "unknown")
    state = str(frame.get("state", "no data")).lower()
    has_bleak = _module_available("bleak")
    has_evdev = _module_available("evdev")
    bluetoothctl = shutil.which("bluetoothctl") is not None
    dbus_socket = Path("/run/dbus/system_bus_socket").exists()
    checks = {
        "python": {
            "ok": sys.version_info >= (3, 10),
            "detail": f"Python {sys.version_info.major}.{sys.version_info.minor}",
        },
        "bleak": {
            "ok": has_bleak,
            "detail": "Bleak Python package available" if has_bleak
                      else "Bleak Python package missing",
        },
        "evdev": {
            "ok": has_evdev,
            "detail": "evdev Python package available" if has_evdev
                      else "evdev Python package missing (optional desktop output)",
        },
        "bluez": {
            "ok": bluetoothctl and dbus_socket,
            "detail": "bluetoothctl and system D-Bus socket detected"
                      if bluetoothctl and dbus_socket
                      else "Check BlueZ, bluetoothctl and the system D-Bus service",
        },
        "session": {
            "ok": display != "unknown",
            "detail": f"{display} session ({session})",
        },
        "daemon": {
            "ok": state == "connected",
            "detail": f"Controller daemon: {state}",
        },
    }
    return checks
