"""Pure touchpad gesture classifier.

This module consumes timestamped contact samples. It is not connected to the live
ET-YO324 stream yet because packet-level contact and coordinate semantics still
need physical validation.
"""
import math


class GestureRecognizer:
    def __init__(self, tap_seconds=0.28, hold_seconds=0.65, swipe_distance=90.0,
                 tap_slop=24.0):
        values = (tap_seconds, hold_seconds, swipe_distance, tap_slop)
        if not all(math.isfinite(float(value)) and float(value) > 0 for value in values):
            raise ValueError("gesture thresholds must be finite and positive")
        if tap_seconds >= hold_seconds or tap_slop >= swipe_distance:
            raise ValueError("tap thresholds must be smaller than hold/swipe thresholds")
        self.tap_seconds = float(tap_seconds)
        self.hold_seconds = float(hold_seconds)
        self.swipe_distance = float(swipe_distance)
        self.tap_slop = float(tap_slop)
        self.reset()

    def reset(self):
        self.start = None
        self.last_time = None
        self.last_point = None
        self.max_distance = 0.0
        self.active = False

    def feed(self, timestamp, x, y, touching):
        """Return one gesture name on release, otherwise None."""
        try:
            timestamp, x, y = float(timestamp), float(x), float(y)
        except (TypeError, ValueError, OverflowError):
            self.reset()
            return None
        if not all(math.isfinite(v) for v in (timestamp, x, y)):
            self.reset()
            return None
        if self.last_time is not None and timestamp < self.last_time:
            self.reset()
            return None
        self.last_time = timestamp
        if not touching:
            if not self.active:
                return None
            start_time, sx, sy = self.start
            duration = max(0.0, timestamp - start_time)
            distance = math.hypot(x - sx, y - sy) if self.last_point else self.max_distance
            distance = max(distance, self.max_distance)
            dx, dy = x - sx, y - sy
            self.reset()
            if distance >= self.swipe_distance:
                if abs(dx) >= abs(dy):
                    return "swipe-right" if dx > 0 else "swipe-left"
                return "swipe-down" if dy > 0 else "swipe-up"
            if duration >= self.hold_seconds and distance <= self.tap_slop:
                return "hold"
            if duration <= self.tap_seconds and distance <= self.tap_slop:
                return "tap"
            return None
        if not self.active:
            self.active = True
            self.start = (timestamp, x, y)
            self.last_point = (x, y)
            return None
        sx, sy = self.start[1], self.start[2]
        self.max_distance = max(self.max_distance, math.hypot(x - sx, y - sy))
        self.last_point = (x, y)
        return None
