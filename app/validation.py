"""Input validation helpers shared by API handlers and tests."""
import math
import statistics


def finite_median(values) -> float:
    """Return the median of finite numeric samples; reject NaN and infinities."""
    numbers = [float(value) for value in values]
    if not numbers or any(not math.isfinite(value) for value in numbers):
        raise ValueError("Sensor samples must be finite numbers")
    return statistics.median(numbers)
