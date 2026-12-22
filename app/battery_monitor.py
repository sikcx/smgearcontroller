"""Read-only battery history and conservative drain-rate estimate."""
from collections import deque
import math
import time


class BatteryHistory:
    """Track reported percentage changes; never infer charge from missing samples."""

    def __init__(self, window=120, minimum_span_seconds=300):
        if not isinstance(window, int) or window < 2:
            raise ValueError("window must be an integer of at least 2")
        if (isinstance(minimum_span_seconds, bool)
                or not isinstance(minimum_span_seconds, (int, float))
                or not math.isfinite(minimum_span_seconds)
                or minimum_span_seconds <= 0):
            raise ValueError("minimum span must be a positive finite number")
        self.samples = deque(maxlen=window)
        self.minimum_span_seconds = float(minimum_span_seconds)

    def reset(self):
        self.samples.clear()

    def add(self, percentage, now=None):
        if (isinstance(percentage, bool)
                or not isinstance(percentage, (int, float))
                or not math.isfinite(percentage)
                or not 0 <= percentage <= 100):
            return False
        now = time.monotonic() if now is None else now
        if (isinstance(now, bool) or not isinstance(now, (int, float))
                or not math.isfinite(now)):
            return False
        if self.samples and now <= self.samples[-1][0]:
            return False
        level = int(percentage)
        if self.samples and level == self.samples[-1][1]:
            return True
        self.samples.append((float(now), level))
        return True

    def report(self):
        if not self.samples:
            return {"samples": 0, "current": None, "minimum": None,
                    "maximum": None, "change_percent": None,
                    "span_seconds": 0.0, "rate_percent_per_hour": None}
        first_time, first_level = self.samples[0]
        last_time, last_level = self.samples[-1]
        span = max(0.0, last_time - first_time)
        change = last_level - first_level
        rate = (change * 3600.0 / span
                if span >= self.minimum_span_seconds else None)
        levels = [level for _, level in self.samples]
        return {"samples": len(self.samples), "current": last_level,
                "minimum": min(levels), "maximum": max(levels),
                "change_percent": change, "span_seconds": span,
                "rate_percent_per_hour": rate}
