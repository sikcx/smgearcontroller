"""Read-only live input checks and deterministic offline self-tests."""
import json
import math
import time
from copy import deepcopy

from .gyro_motion import GyroMotion

BUTTONS = ("trigger", "click", "home", "back", "vol_up", "vol_down")


def live_available(frame):
    """Older external daemons may not provide diagnostics."""
    d = frame.get("diagnostics")
    if frame.get("state") != "connected" or not isinstance(d, dict):
        return False
    return (isinstance(d.get("session"), str) and isinstance(d.get("buttons"), dict)
            and all(isinstance(d.get(k), int) and d[k] >= 0
                    for k in ("epoch", "packets", "samples", "touch_moves"))
            and d["samples"] > 0
            and all(isinstance(v, int) and v >= 0 for v in d["buttons"].values())
            and all(isinstance(d.get(k), (list, tuple)) and len(d[k]) == 3
                    and all(isinstance(v, (int, float)) and math.isfinite(v) for v in d[k])
                    for k in ("gyro_sum", "gyro_squared")))


class LiveTest:
    def __init__(self, frame, now=None):
        diagnostics = frame.get("diagnostics")
        if not live_available(frame):
            raise ValueError("Connect the bundled daemon and wait for live telemetry first.")
        self.base = deepcopy(diagnostics)
        self.latest = deepcopy(diagnostics)
        self.started = time.monotonic() if now is None else now
        self.ended = None
        self.interrupted = False
        self.touch_bounds = None
        self.update(frame, self.started)

    def update(self, frame, now=None):
        if self.ended is not None:
            return
        diagnostics = frame.get("diagnostics") if live_available(frame) else {}
        if (not diagnostics or diagnostics.get("session") != self.base.get("session")
                or diagnostics.get("epoch") != self.base.get("epoch")
                or diagnostics.get("samples", 0) < self.base.get("samples", 0)):
            self.interrupted = True
            self.stop(now)
            return
        self.latest = deepcopy(diagnostics)
        touch = frame.get("touch")
        if isinstance(touch, (list, tuple)) and len(touch) == 2 and all(
                isinstance(v, (int, float)) and math.isfinite(v) for v in touch):
            x, y = touch
            if self.touch_bounds is None:
                self.touch_bounds = [x, x, y, y]
            else:
                a, b, c, d = self.touch_bounds
                self.touch_bounds = [min(a, x), max(b, x), min(c, y), max(d, y)]

    def stop(self, now=None):
        if self.ended is None:
            self.ended = time.monotonic() if now is None else now

    def results(self):
        base, current = self.base, self.latest
        packets = max(0, current["packets"] - base["packets"])
        samples = max(0, current["samples"] - base["samples"])
        buttons = {key: max(0, current["buttons"].get(key, 0) - base["buttons"].get(key, 0))
                   for key in BUTTONS}
        moves = max(0, current["touch_moves"] - base["touch_moves"])
        spread = [0., 0., 0.]
        if samples:
            for i in range(3):
                mean = (current["gyro_sum"][i] - base["gyro_sum"][i]) / samples
                square = (current["gyro_squared"][i] - base["gyro_squared"][i]) / samples
                spread[i] = math.sqrt(max(0., square - mean * mean))
        bounds = self.touch_bounds
        span = max(bounds[1] - bounds[0], bounds[3] - bounds[2]) if bounds else 0
        checks = {"stream": packets >= 10 and samples >= 30,
                  "buttons": all(buttons.values()),
                  "touchpad": moves >= 10 and span >= 50,
                  "gyro": max(spread) >= 25}
        return {"packets": packets, "samples": samples, "button_presses": buttons,
                "touch_moves": moves, "touch_span_raw": span, "gyro_sigma_raw": spread,
                "checks": checks, "interrupted": self.interrupted}

    def report(self, now=None):
        end = self.ended if self.ended is not None else (time.monotonic() if now is None else now)
        return {"format": "gearvr-live-test-v1", "seconds": round(max(0, end - self.started), 1),
                **self.results()}

    def report_text(self):
        return json.dumps(self.report(), indent=2)


def run_self_tests():
    """Exercise local math and config validation without emitting input events."""
    from . import input_config

    def motion():
        samples = [{"t": i * 4800, "gyro": [0, 0, 1000]} for i in range(11)]
        settings = {"smoothing": 0, "deadzone": 0, "max_speed": 6000}
        dx, dy = GyroMotion().update(samples, settings, {})
        return dx > 0 and dy == 0

    def drift():
        samples = [{"t": i * 4800, "gyro": [3, 3, 3]} for i in range(20)]
        return GyroMotion().update(samples, {"deadzone": 12}, {}) == (0, 0)

    def gap():
        samples = [{"t": 0, "gyro": [0, 0, 1000]}, {"t": 100000, "gyro": [0, 0, 1000]}]
        return GyroMotion().update(samples, {}, {}) == (0, 0)

    def config():
        input_config.validate_text("[pointer]\nspeed = 1.5\n")
        try:
            input_config.validate_text("[pointer]\nspeed = -1\n")
        except ValueError:
            return True
        return False

    results = {}
    for name, check in (("Gyro movement", motion), ("Stationary deadzone", drift),
                        ("Dropped-sample guard", gap), ("Configuration validation", config)):
        try:
            results[name] = bool(check())
        except Exception:
            results[name] = False
    return results
