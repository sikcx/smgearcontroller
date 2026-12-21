"""Raw-count gyro rate integration for the dashboard's optional virtual mouse.

The packet clock is treated as nominally 1 MHz. Physical angular units and
axis directions require measurement on each controller orientation.
"""
import math
import statistics

TICKS_PER_SECOND = 1_000_000
REFERENCE_DT = 0.0048  # approximately observed within-packet sample spacing
MAX_SAMPLE_DT = 0.012  # reject gaps spanning missing samples
MAX_RAW_RATE = 2500.0
# Nominal scale used by gearvr-controller 0.1.2. Hardware verification is pending.
RADIANS_PER_SECOND_PER_COUNT = 0.00122179161
PIXELS_PER_RADIAN = 1.5 / RADIANS_PER_SECOND_PER_COUNT
AXES = ("x", "y", "z")


def stationary_quality(samples):
    """Conservative raw-count checks for an explicit stationary calibration."""
    if len(samples) < 12:
        raise ValueError("At least 12 distinct samples are required")
    if any(not isinstance(s, dict) for s in samples):
        raise ValueError("Invalid sensor sample")
    timestamps = [s.get("timestamp_raw") for s in samples]
    if any(not isinstance(t, int) for t in timestamps) or len(set(timestamps)) != len(samples):
        raise ValueError("At least 12 distinct timestamped samples are required")
    result = {}
    for field, limit, spread_limit in (("gyroscope_raw", 80, 30),
                                       ("accelerometer_raw", None, 40)):
        result[field] = {}
        for axis in AXES:
            values = [float(s[field][axis]) for s in samples]
            if any(not math.isfinite(v) or abs(v) > 32768 for v in values):
                raise ValueError("Invalid raw sensor value")
            median = statistics.median(values)
            deviations = sorted(abs(v - median) for v in values)
            p90 = deviations[min(len(deviations) - 1, math.ceil(len(deviations) * .9) - 1)]
            if (limit is not None and abs(median) > limit) or p90 > spread_limit:
                raise ValueError("Controller moved or gyro rate is too high; hold it still and retry")
            result[field][axis] = {"median": median, "p90_deviation": p90}
    return result


class GyroMotion:
    def __init__(self):
        self.reset()

    def reset(self):
        self.timestamp = None
        self.filtered = [0.0, 0.0]
        self.remainder = [0.0, 0.0]
        self.profile = None
        self.backward_tick = None

    def update(self, samples, settings, offset):
        """Return integer X/Y deltas, integrating each new sample once."""
        axes = (settings.get("horizontal_axis", "z"), settings.get("vertical_axis", "x"))
        if any(axis not in AXES for axis in axes):
            self.reset()
            return 0, 0
        try:
            numeric = [float(settings.get(k, default)) for k, default in (
                ("smoothing", .15), ("deadzone", 12), ("sensitivity", 1),
                ("x_sensitivity", 1), ("y_sensitivity", 1),
                ("response_curve", 1), ("max_speed", 1800))]
            if not all(math.isfinite(v) for v in numeric):
                raise ValueError("Nonfinite setting")
            smoothing = max(0.0, min(.95, float(settings.get("smoothing", .15))))
            deadzone = max(0.0, min(80.0, float(settings.get("deadzone", 12))))
            gain = max(.05, min(10., float(settings.get("sensitivity", 1))))
            gains = [min(10., gain * max(.05, min(10., float(settings.get(k, 1)))))
                     for k in ("x_sensitivity", "y_sensitivity")]
            curve = max(.5, min(2.5, float(settings.get("response_curve", 1))))
            speed = max(100., min(6000., float(settings.get("max_speed", 1800))))
            bias = [float(offset.get(axis, 0)) for axis in AXES]
            if not all(math.isfinite(v) for v in [smoothing, deadzone, *gains, curve, speed, *bias]):
                raise ValueError("Nonfinite setting")
        except (ValueError, TypeError, OverflowError):
            self.reset()
            return 0, 0
        invert = [bool(settings.get(k, False)) for k in ("invert_x", "invert_y")]
        profile = (axes, smoothing, deadzone, tuple(gains), curve, speed, tuple(bias), tuple(invert))
        if profile != self.profile:
            self.reset()
            self.profile = profile
        total = [0.0, 0.0]
        for sample in samples:
            try:
                tick = int(sample["t"]) & 0xffffffff
                raw = [float(v) for v in sample["gyro"]]
                if len(raw) != 3 or not all(math.isfinite(v) for v in raw):
                    continue
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
            if self.timestamp is None:
                self.timestamp = tick
                continue
            ticks = (tick - self.timestamp) & 0xffffffff
            if ticks == 0:
                continue
            if ticks >= 0x80000000:
                # A restarted controller clock can run behind the old clock.
                # Require two increasing backward samples before re-anchoring.
                if self.backward_tick is not None:
                    step = (tick - self.backward_tick) & 0xffffffff
                    if 0 < step <= MAX_SAMPLE_DT * TICKS_PER_SECOND:
                        self.timestamp = tick
                        self.backward_tick = None
                        self.filtered = [0., 0.]
                        self.remainder = [0., 0.]
                        continue
                self.backward_tick = tick
                continue
            self.backward_tick = None
            self.timestamp = tick
            dt = ticks / TICKS_PER_SECOND
            corrected = [raw[i] - bias[i] for i in range(3)]
            if dt > MAX_SAMPLE_DT or any(abs(v) > MAX_RAW_RATE for v in corrected):
                self.filtered = [0., 0.]
                self.remainder = [0., 0.]
                continue  # never integrate across a gap or a spike
            alpha = 1.0 if smoothing == 0 else 1 - smoothing ** (dt / REFERENCE_DT)
            delta = []
            for i, axis in enumerate(axes):
                value = corrected[AXES.index(axis)]
                value = math.copysign(max(0., abs(value) - deadzone), value)
                value = math.copysign((abs(value) / MAX_RAW_RATE) ** curve * MAX_RAW_RATE, value)
                self.filtered[i] += alpha * (value - self.filtered[i])
                rate = self.filtered[i] * RADIANS_PER_SECOND_PER_COUNT
                delta.append(rate * dt * PIXELS_PER_RADIAN * gains[i] * (-1 if invert[i] else 1))
            length = math.hypot(*delta)
            if length > speed * dt:
                delta = [v * speed * dt / length for v in delta]
            for i in range(2):
                total[i] += delta[i]
        out = []
        for i in range(2):
            value = total[i] + self.remainder[i]
            if abs(value - round(value)) < 1e-9:
                value = float(round(value))  # avoid packet grouping changing integer boundaries
            whole = int(value)
            self.remainder[i] = value - whole
            out.append(whole)
        return tuple(out)
