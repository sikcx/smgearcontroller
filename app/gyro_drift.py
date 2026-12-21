"""Bounded, read-only gyro drift and noise estimates for the desktop UI."""
from collections import deque
import math
import statistics


class GyroDriftMonitor:
    """Estimate recent raw gyro bias and noise without changing pointer output."""

    def __init__(self, window=120):
        if not isinstance(window, int) or window < 2:
            raise ValueError("window must be an integer of at least 2")
        self.samples = deque(maxlen=window)

    def reset(self):
        self.samples.clear()

    def add(self, values):
        if not isinstance(values, (list, tuple)) or len(values) < 3:
            return False
        try:
            vector = tuple(float(value) for value in values[:3])
        except (TypeError, ValueError, OverflowError):
            return False
        if not all(math.isfinite(value) and abs(value) <= 32768 for value in vector):
            return False
        self.samples.append(vector)
        return True

    def report(self):
        if not self.samples:
            return {"samples": 0, "mean": None, "sigma": None, "magnitude": None,
                    "quality": "no data"}
        means, sigmas = [], []
        for axis in range(3):
            values = [sample[axis] for sample in self.samples]
            means.append(statistics.fmean(values))
            sigmas.append(statistics.pstdev(values) if len(values) > 1 else 0.0)
        magnitude = math.sqrt(sum(value * value for value in means))
        noise = math.sqrt(sum(value * value for value in sigmas))
        if len(self.samples) < 12:
            quality = "collecting"
        elif noise > 80:
            quality = "noisy"
        elif noise > 30:
            quality = "variable"
        else:
            quality = "steady"
        return {"samples": len(self.samples), "mean": means, "sigma": sigmas,
                "magnitude": magnitude, "noise_magnitude": noise, "quality": quality}
