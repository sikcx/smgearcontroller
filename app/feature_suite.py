"""Validated experimental feature settings and desktop integration probes.

No hardware is opened by importing this module. The virtual gamepad device
is created only after an explicit call to VirtualGamepad.enable().
"""
from __future__ import annotations

import json
import math
import ctypes.util
import os
import shutil
import tempfile
import subprocess
from pathlib import Path

from .air_config import validate_air

BACKUP_FORMAT = "gvr-control-deck-backup-v2"
GESTURES = ("tap", "hold", "swipe-left", "swipe-right", "swipe-up", "swipe-down")
GESTURE_ACTIONS = ("none", "mouse-left-click", "mouse-right-click", "scroll-up",
                   "scroll-down", "pause-air-mouse", "recenter-pointer")
GAMEPAD_BUTTONS = ("south", "east", "west", "north", "left_shoulder",
                   "right_shoulder", "select", "start", "left_stick", "right_stick")
APP_PROFILE_DEFAULTS = {"air_mouse": {}, "gesture_actions": {}, "gamepad": {}, "label": ""}


def validate_gesture_actions(value):
    if not isinstance(value, dict) or len(value) > len(GESTURES):
        raise ValueError("Gesture actions must be an object with at most six entries")
    result = {}
    for gesture, action in value.items():
        if gesture not in GESTURES or action not in GESTURE_ACTIONS:
            raise ValueError(f"Unsupported gesture/action: {gesture!r} → {action!r}")
        result[gesture] = action
    return result


def validate_app_profiles(value):
    if not isinstance(value, dict) or len(value) > 50:
        raise ValueError("Application profiles must be an object with at most 50 entries")
    result = {}
    for app_id, profile in value.items():
        if (not isinstance(app_id, str) or not app_id or len(app_id) > 128
                or any(ord(char) < 32 for char in app_id)):
            raise ValueError("Application match must be a printable executable or desktop ID")
        if not isinstance(profile, dict) or set(profile) - set(APP_PROFILE_DEFAULTS):
            raise ValueError(f"Invalid application profile: {app_id}")
        label = profile.get("label", "")
        if not isinstance(label, str) or len(label) > 48:
            raise ValueError("Application profile label must be at most 48 characters")
        air = profile.get("air_mouse", {})
        actions = validate_gesture_actions(profile.get("gesture_actions", {}))
        gamepad = validate_gamepad_config(profile.get("gamepad", {}))
        if not isinstance(air, dict):
            raise ValueError("air_mouse must be an object")
        validate_air(air, allow_extra=True)
        result[app_id] = {"label": label, "air_mouse": air,
                          "gesture_actions": actions, "gamepad": gamepad}
    return result


def validate_gamepad_config(value):
    if not isinstance(value, dict):
        raise ValueError("Gamepad settings must be an object")
    enabled = value.get("enabled", False)
    mode = value.get("mode", "disabled")
    sensitivity = value.get("sensitivity", 1.0)
    deadzone = value.get("deadzone", 0.12)
    response_curve = value.get("response_curve", 1.0)
    invert_x = value.get("invert_x", False)
    invert_y = value.get("invert_y", False)
    default_map = {"trigger": "south", "click": "east", "home": "start",
                   "back": "select", "vol_up": "right_shoulder",
                   "vol_down": "left_shoulder"}
    button_map = value.get("button_map", default_map)
    if not isinstance(enabled, bool) or mode not in ("disabled", "gyro", "touchpad", "hybrid"):
        raise ValueError("Invalid gamepad enable state or mode")
    if not isinstance(button_map, dict) or set(button_map) - set(default_map):
        raise ValueError("Invalid physical button mapping")
    if any(target not in (None, "none", "south", "east", "west", "north",
                          "left_shoulder", "right_shoulder", "select", "start",
                          "left_stick", "right_stick") for target in button_map.values()):
        raise ValueError("Unsupported virtual gamepad button")
    button_map = {key: (None if button_map.get(key, target) == "none"
                           else button_map.get(key, target))
                  for key, target in default_map.items()}
    if (isinstance(sensitivity, bool) or not isinstance(sensitivity, (int, float))
            or not math.isfinite(sensitivity) or not 0.1 <= sensitivity <= 4.0):
        raise ValueError("Gamepad sensitivity must be between 0.1 and 4.0")
    if (isinstance(deadzone, bool) or not isinstance(deadzone, (int, float))
            or not math.isfinite(deadzone) or not 0 <= deadzone <= 0.8):
        raise ValueError("Gamepad deadzone must be between 0 and 0.8")
    if (isinstance(response_curve, bool) or not isinstance(response_curve, (int, float))
            or not math.isfinite(response_curve) or not 0.5 <= response_curve <= 2.5):
        raise ValueError("Gamepad response curve must be between 0.5 and 2.5")
    if not isinstance(invert_x, bool) or not isinstance(invert_y, bool):
        raise ValueError("Gamepad axis inversion flags must be boolean")
    if enabled and mode == "disabled":
        raise ValueError("Select gyro, touchpad or hybrid mode before enabling")
    return {"enabled": enabled, "mode": mode, "sensitivity": float(sensitivity),
            "deadzone": float(deadzone), "response_curve": float(response_curve),
            "invert_x": invert_x, "invert_y": invert_y, "button_map": button_map}


def touchpad_to_stick(touch, sensitivity=1.0, deadzone=0.12,
                      response_curve=1.0, invert_x=False, invert_y=False):
    """Convert a 0..1023 touchpad position into a bounded left-stick vector."""
    if not isinstance(touch, (list, tuple)) or len(touch) < 2:
        return (0, 0)
    if (isinstance(sensitivity, bool) or not isinstance(sensitivity, (int, float))
            or not math.isfinite(sensitivity) or not 0.1 <= sensitivity <= 4.0):
        raise ValueError("Gamepad sensitivity must be between 0.1 and 4.0")
    if (isinstance(deadzone, bool) or not isinstance(deadzone, (int, float))
            or not math.isfinite(deadzone) or not 0 <= deadzone <= 0.8):
        raise ValueError("Gamepad deadzone must be between 0 and 0.8")
    if (isinstance(response_curve, bool) or not isinstance(response_curve, (int, float))
            or not math.isfinite(response_curve) or not 0.5 <= response_curve <= 2.5):
        raise ValueError("Gamepad response curve must be between 0.5 and 2.5")
    if not isinstance(invert_x, bool) or not isinstance(invert_y, bool):
        raise ValueError("Gamepad axis inversion flags must be boolean")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
           for v in touch[:2]):
        raise ValueError("Touchpad coordinates must be finite numbers")
    x = max(0.0, min(1023.0, float(touch[0])))
    y = max(0.0, min(1023.0, float(touch[1])))
    axis_x, axis_y = (x - 511.5) / 511.5, (y - 511.5) / 511.5
    raw_radius = math.hypot(axis_x, axis_y)
    if raw_radius > 1.0:
        axis_x /= raw_radius
        axis_y /= raw_radius
    radius = min(1.0, raw_radius)
    if radius <= deadzone:
        return (0, 0)
    scaled_radius = min(1.0, (radius - deadzone) / max(0.001, 1.0 - deadzone)
                        * sensitivity)
    curved_radius = scaled_radius ** float(response_curve)
    factor = curved_radius / radius
    if invert_x:
        axis_x = -axis_x
    if invert_y:
        axis_y = -axis_y
    return (round(axis_x * factor * 32767), round(axis_y * factor * 32767))


def integration_report():
    """Report available desktop integration tools without launching them."""
    return {
        "steam": shutil.which("steam") or shutil.which("steam-runtime"),
        "steamcmd": shutil.which("steamcmd"),
        "sdl2": shutil.which("sdl2-config"),
        "sdl3": shutil.which("sdl3-config"),
        "session": os.environ.get("XDG_SESSION_TYPE", "unknown"),
        "display": "Wayland" if os.environ.get("WAYLAND_DISPLAY") else
                   "X11" if os.environ.get("DISPLAY") else "unknown",
        "steam_runtime": bool(os.environ.get("STEAM_RUNTIME") or
                             os.environ.get("STEAM_COMPAT_DATA_PATH")),
        "sdl2_library": ctypes.util.find_library("SDL2"),
        "sdl3_library": ctypes.util.find_library("SDL3"),
        "uinput_writable": os.access("/dev/uinput", os.W_OK),
    }


class VirtualGamepad:
    """Small explicit-lifecycle uinput gamepad; never opens on construction."""

    def __init__(self):
        self.device = None
        self.error = None

    @property
    def enabled(self):
        return self.device is not None

    def enable(self):
        if self.device is not None:
            return {"enabled": True, "name": "GVR Control Deck Virtual Gamepad"}
        try:
            from evdev import UInput, ecodes as e
            from evdev.device import AbsInfo
            caps = {
                e.EV_KEY: [e.BTN_SOUTH, e.BTN_EAST, e.BTN_WEST, e.BTN_NORTH,
                           e.BTN_TL, e.BTN_TR, e.BTN_SELECT, e.BTN_START,
                           e.BTN_THUMBL, e.BTN_THUMBR],
                e.EV_ABS: {
                    e.ABS_X: AbsInfo(0, -32768, 32767, 0, 0, 0),
                    e.ABS_Y: AbsInfo(0, -32768, 32767, 0, 0, 0),
                    e.ABS_RX: AbsInfo(0, -32768, 32767, 0, 0, 0),
                    e.ABS_RY: AbsInfo(0, -32768, 32767, 0, 0, 0),
                },
            }
            self.device = UInput(caps, name="GVR Control Deck Virtual Gamepad")
            self.error = None
            return {"enabled": True, "name": "GVR Control Deck Virtual Gamepad"}
        except Exception as exc:
            self.error = str(exc)
            self.device = None
            raise RuntimeError(f"Could not create virtual gamepad: {exc}") from exc

    def write_button(self, button, pressed):
        if self.device is None:
            raise RuntimeError("Virtual gamepad is disabled")
        from evdev import ecodes as e
        names = {"south": e.BTN_SOUTH, "east": e.BTN_EAST, "west": e.BTN_WEST,
                 "north": e.BTN_NORTH, "left_shoulder": e.BTN_TL,
                 "right_shoulder": e.BTN_TR, "select": e.BTN_SELECT,
                 "start": e.BTN_START, "left_stick": e.BTN_THUMBL,
                 "right_stick": e.BTN_THUMBR}
        if button not in names or not isinstance(pressed, bool):
            raise ValueError("Invalid gamepad button event")
        self.device.write(e.EV_KEY, names[button], int(pressed))
        self.device.syn()

    def write_axis(self, axis, value):
        if self.device is None:
            raise RuntimeError("Virtual gamepad is disabled")
        from evdev import ecodes as e
        names = {"left_x": e.ABS_X, "left_y": e.ABS_Y,
                 "right_x": e.ABS_RX, "right_y": e.ABS_RY}
        if axis not in names or isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("Invalid gamepad axis event")
        if not math.isfinite(value):
            raise ValueError("Axis value must be finite")
        self.device.write(e.EV_ABS, names[axis], max(-32768, min(32767, int(value))))
        self.device.syn()

    def disable(self):
        device, self.device = self.device, None
        if device is not None:
            device.close()
        return {"enabled": False}


def make_backup(settings, profiles, calibration, daemon_config="",
                gesture_actions=None, app_profiles=None, gamepad=None, theme=None):
    payload = {
        "format": BACKUP_FORMAT,
        "settings": settings,
        "profiles": profiles,
        "calibration": calibration,
        "daemon_config": daemon_config if isinstance(daemon_config, str) else "",
        "gesture_actions": validate_gesture_actions(gesture_actions or {}),
        "app_profiles": validate_app_profiles(app_profiles or {}),
        "gamepad": validate_gamepad_config(gamepad or {}),
        "theme": theme if theme in ("Purple", "Red", "Matrix AMOLED", "The Classic") else "Purple",
    }
    if not all(isinstance(item, dict) for item in (settings, profiles, calibration)):
        raise ValueError("Settings, profiles and calibration must be objects")
    return payload


def validate_backup(payload):
    if not isinstance(payload, dict) or payload.get("format") not in (
            BACKUP_FORMAT, "gearvr-control-center-backup-v1"):
        raise ValueError("Unsupported GVR Control Deck backup")
    for key in ("settings", "profiles", "calibration"):
        if not isinstance(payload.get(key), dict):
            raise ValueError(f"Backup is missing {key}")
    if len(payload["profiles"]) > 50:
        raise ValueError("Backup contains too many profiles")
    validate_gesture_actions(payload.get("gesture_actions", {}))
    validate_app_profiles(payload.get("app_profiles", {}))
    validate_gamepad_config(payload.get("gamepad", {}))
    config = payload.get("daemon_config", "")
    if not isinstance(config, str) or len(config) > 50000 or "\x00" in config:
        raise ValueError("Invalid daemon configuration in backup")
    return payload


def write_backup(path, payload):
    payload = validate_backup(payload)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False) as stream:
            temp = Path(stream.name)
            json.dump(payload, stream, indent=2, allow_nan=False)
            stream.write("\n")
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return path


def read_backup(path):
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError) as exc:
        raise ValueError(f"Could not read backup: {exc}") from exc
    return validate_backup(payload)


def active_application_id():
    """Best-effort X11 active process ID; Wayland deliberately reports unavailable."""
    if not os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        return None
    try:
        window = subprocess.run(["xdotool", "getactivewindow"], capture_output=True,
                                text=True, timeout=0.25, check=True).stdout.strip()
        pid = subprocess.run(["xdotool", "getwindowpid", window], capture_output=True,
                             text=True, timeout=1, check=True).stdout.strip()
        if not pid.isdigit():
            return None
        return Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()[:128] or None
    except (OSError, subprocess.SubprocessError):
        return None


def load_feature_state(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    if not isinstance(data, dict):
        raise ValueError("Feature state must be an object")
    return {
        "gesture_actions": validate_gesture_actions(data.get("gesture_actions", {})),
        "app_profiles": validate_app_profiles(data.get("app_profiles", {})),
        "gamepad": validate_gamepad_config(data.get("gamepad", {})),
    }


def save_feature_state(path, state):
    clean = {
        "gesture_actions": validate_gesture_actions(state.get("gesture_actions", {})),
        "app_profiles": validate_app_profiles(state.get("app_profiles", {})),
        "gamepad": validate_gamepad_config(state.get("gamepad", {})),
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         delete=False) as stream:
            temp = Path(stream.name)
            json.dump(clean, stream, indent=2, allow_nan=False)
            stream.write("\n")
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)
    return clean
