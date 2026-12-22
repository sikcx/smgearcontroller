"""Non-GTK desktop backend. The monitor never starts or stops the daemon."""
import json
import math
import http.client
import os
import statistics
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from .daemon_control import DaemonControl, ROOT
from .gyro_motion import stationary_quality
from . import input_config
from .air_config import AIR_DEFAULTS, validate_air
from .settings_lock import read_for_update, settings_transaction

CONFIG_DIR = Path.home() / ".config" / "gearvr-control-center"
SETTINGS = CONFIG_DIR / "settings.json"
CALIBRATION = CONFIG_DIR / "calibration.json"
CALIBRATION_HISTORY = CONFIG_DIR / "calibration-history.json"
CALIBRATION_HISTORY_LIMIT = 10
DAEMON_CONFIG = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "vrcontroller" / "config.toml"


def read_json(path, default, strict=False):
    try:
        data = json.loads(path.read_text())
        if not isinstance(data, dict):
            raise ValueError(f"{path.name} must contain a JSON object")
        return data
    except FileNotFoundError:
        return default
    except (OSError, ValueError) as exc:
        if strict:
            raise ValueError(f"Cannot read {path}: {exc}") from exc
        return default


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            json.dump(data, f, indent=2, allow_nan=False)
        temp.replace(path)
    finally:
        if temp:
            temp.unlink(missing_ok=True)


def load_air():
    section = read_json(SETTINGS, {}, strict=True).get("air_mouse", {})
    if not isinstance(section, dict):
        raise ValueError("air_mouse must be an object")
    values = dict(AIR_DEFAULTS, **section)
    validate_air(values, allow_extra=True)
    return values


def save_air(values):
    validate_air(values)
    with settings_transaction(SETTINGS):
        data = read_for_update(SETTINGS, {})
        if not isinstance(data.get("air_mouse", {}), dict):
            raise ValueError("air_mouse must be an object")
        merged = {**data.get("air_mouse", {}), **values}
        validate_air({**AIR_DEFAULTS, **merged}, allow_extra=True)
        data["air_mouse"] = merged
        write_json(SETTINGS, data)


def _valid_calibration_snapshot(value):
    if not isinstance(value, dict):
        raise ValueError("Calibration snapshot must be an object")
    if (isinstance(value.get("samples"), bool) or
            not isinstance(value.get("samples"), int) or value["samples"] < 1):
        raise ValueError("Calibration snapshot sample count is invalid")
    if (isinstance(value.get("updated"), bool) or
            not isinstance(value.get("updated"), int) or value["updated"] < 0):
        raise ValueError("Calibration snapshot timestamp is invalid")
    for key in ("gyroscope_offset", "accelerometer_offset"):
        axes = value.get(key)
        if not isinstance(axes, dict) or set(axes) != set("xyz"):
            raise ValueError(f"Calibration snapshot {key} is invalid")
        for number in axes.values():
            if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number):
                raise ValueError(f"Calibration snapshot {key} contains an invalid value")
    quality = value.get("stationary_quality")
    if not isinstance(quality, dict):
        raise ValueError("Calibration snapshot quality summary is invalid")
    for sensor in ("gyroscope_raw", "accelerometer_raw"):
        axes = quality.get(sensor)
        if not isinstance(axes, dict) or set(axes) != set("xyz"):
            raise ValueError(f"Calibration snapshot {sensor} quality is invalid")
        for axis_data in axes.values():
            if not isinstance(axis_data, dict):
                raise ValueError("Calibration quality axis must be an object")
            for metric in ("median", "p90_deviation"):
                number = axis_data.get(metric)
                if (isinstance(number, bool) or not isinstance(number, (int, float))
                        or not math.isfinite(number)):
                    raise ValueError(f"Calibration quality {metric} is invalid")
            if axis_data["p90_deviation"] < 0:
                raise ValueError("Calibration quality spread cannot be negative")
    return value


def load_calibration_history():
    data = read_json(CALIBRATION_HISTORY, {"snapshots": []}, strict=True)
    snapshots = data.get("snapshots")
    if not isinstance(snapshots, list) or len(snapshots) > CALIBRATION_HISTORY_LIMIT:
        raise ValueError("Calibration history is invalid")
    return [_valid_calibration_snapshot(item) for item in snapshots]


def restore_calibration_snapshot(index):
    snapshots = load_calibration_history()
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(snapshots):
        raise ValueError("Select a valid calibration snapshot")
    selected = dict(snapshots[index])
    _valid_calibration_snapshot(selected)
    write_json(CALIBRATION, selected)
    return selected


def save_calibration(samples):
    quality = stationary_quality(samples)
    result = {"samples": len(samples), "updated": int(time.time()), "stationary_quality": quality}
    for field in ("gyroscope_raw", "accelerometer_raw"):
        result[field.replace("_raw", "_offset")] = {
            axis: statistics.median(s[field][axis] for s in samples) for axis in "xyz"}
    _valid_calibration_snapshot(result)
    history = load_calibration_history()
    history.insert(0, result)
    write_json(CALIBRATION_HISTORY, {"snapshots": history[:CALIBRATION_HISTORY_LIMIT]})
    write_json(CALIBRATION, result)
    return result


def stream_frames(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as response:
        for line in response:
            if line.startswith(b"data:"):
                frame = json.loads(line[5:])
                if not isinstance(frame, dict):
                    raise ValueError("Invalid daemon status frame")
                yield frame


class DesktopClient:
    """Callbacks run on worker threads. The caller marshals them to its UI loop."""
    def __init__(self, on_frame, on_error):
        self.on_frame = on_frame
        self.on_error = on_error
        self.closed = threading.Event()
        self.thread = None

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self.monitor, name="desktop-monitor", daemon=True)
            self.thread.start()

    def close(self):
        # Deliberately no daemon control operation here.
        self.closed.set()

    def monitor(self):
        delay = 1
        while not self.closed.is_set():
            try:
                owner = DaemonControl().status()["owner"]
                try:
                    frames = stream_frames("http://127.0.0.1:8765/desktop-events")
                    for frame in frames:
                        if self.closed.is_set():
                            return
                        delay = 1
                        self.on_frame(dict(frame, owner=owner))
                    raise OSError("Status stream closed")
                except urllib.error.HTTPError as exc:
                    if exc.code != 404:
                        raise
                # Older external daemons expose only the full event stream.
                last = 0
                for frame in stream_frames("http://127.0.0.1:8765/events"):
                    if self.closed.is_set():
                        return
                    if time.monotonic() - last < .2:
                        continue
                    last = time.monotonic()
                    packet = frame.get("packet") or {}
                    self.on_frame({"state": frame.get("state"), "address": frame.get("address"),
                                   "rate": frame.get("rate"), "buttons": packet.get("buttons", []),
                                   "touch": packet.get("touch"), "imu": (packet.get("imu") or [])[-1:],
                                   "owner": owner})
            except (OSError, ValueError, http.client.HTTPException, urllib.error.URLError) as exc:
                detail = DaemonControl().last_error()
                self.on_error(detail or str(exc))
            if self.closed.wait(delay):
                break
            delay = min(delay * 2, 10)

    def action(self, action, callback):
        if action not in ("start", "stop", "restart"):
            raise ValueError("Unknown action")
        def run():
            try:
                p = subprocess.run([sys.executable, "-m", "app.daemon_control", action],
                                   cwd=ROOT, capture_output=True, text=True, timeout=35)
                result = json.loads(p.stdout)
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                result = {"ok": False, "message": str(exc)}
            if not self.closed.is_set():
                callback(result)
        threading.Thread(target=run, name="desktop-action", daemon=True).start()

    def calibrate(self, callback, progress_callback=None):
        def run():
            try:
                samples, seen = [], set()
                end = time.monotonic() + 5
                started = time.monotonic()
                for frame in stream_frames("http://127.0.0.1:8765/events", timeout=3):
                    if self.closed.is_set():
                        return
                    if frame.get("state") != "connected":
                        raise ValueError("Controller is not connected")
                    for sample in (frame.get("packet") or {}).get("imu", []):
                        tick = sample["t"]
                        if tick not in seen:
                            seen.add(tick)
                            samples.append({"timestamp_raw": tick,
                                            "gyroscope_raw": dict(zip("xyz", sample["gyro"])),
                                            "accelerometer_raw": dict(zip("xyz", sample["accel"]))})
                    remaining = max(0.0, end - time.monotonic())
                    if progress_callback and not self.closed.is_set():
                        progress_callback({"seconds": min(5, int(time.monotonic() - started)),
                                           "remaining": remaining, "samples": len(samples)})
                    if time.monotonic() >= end:
                        break
                else:
                    raise ValueError("Status stream ended before calibration completed")
                calibration = save_calibration(samples[-500:])
                quality = calibration["stationary_quality"]
                gyro_spread = max(quality["gyroscope_raw"][axis]["p90_deviation"] for axis in "xyz")
                accel_spread = max(quality["accelerometer_raw"][axis]["p90_deviation"] for axis in "xyz")
                result = {"ok": True, "message": (
                    f"Calibration saved · {calibration['samples']} samples · "
                    f"gyro P90 spread ≤ {gyro_spread:.1f} raw · "
                    f"accel P90 spread ≤ {accel_spread:.1f} raw. "
                    "Values are uncalibrated raw counts.")}
            except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError,
                    http.client.HTTPException, urllib.error.URLError) as exc:
                result = {"ok": False, "message": str(exc)}
            if not self.closed.is_set():
                callback(result)
        threading.Thread(target=run, name="desktop-calibration", daemon=True).start()

