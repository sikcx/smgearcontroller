"""Read-only observed touchpad range statistics for the desktop preview."""
import math


class TouchpadRangeTracker:
    """Track the min/max coordinates seen in UI status samples, not raw BLE packets."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.count = 0
        self.minimum = [None, None]
        self.maximum = [None, None]

    def add(self, point):
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            return False
        try:
            values = [float(point[0]), float(point[1])]
        except (TypeError, ValueError, OverflowError):
            return False
        if not all(math.isfinite(value) and 0 <= value <= 1023 for value in values):
            return False
        self.count += 1
        for axis, value in enumerate(values):
            self.minimum[axis] = value if self.minimum[axis] is None else min(self.minimum[axis], value)
            self.maximum[axis] = value if self.maximum[axis] is None else max(self.maximum[axis], value)
        return True

    def snapshot(self):
        if not self.count:
            return {"count": 0, "x": None, "y": None}
        result = {"count": self.count}
        for index, axis in enumerate(("x", "y")):
            low, high = self.minimum[index], self.maximum[index]
            result[axis] = {
                "minimum": low,
                "maximum": high,
                "coverage_percent": (high - low) / 1023 * 100,
            }
        return result
