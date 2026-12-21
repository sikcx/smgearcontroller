"""Bounded, privacy-conscious exports for the native session monitor."""
import csv
import io
import json
import math
from datetime import datetime, timezone


def _vector(value):
    if not isinstance(value, (list, tuple)) or len(value) < 3:
        return [None, None, None]
    result = []
    for item in value[:3]:
        if isinstance(item, (int, float)) and math.isfinite(item):
            result.append(item)
        else:
            result.append(None)
    return result


def _clean_sample(sample):
    touch = sample.get("touch")
    if not isinstance(touch, (list, tuple)) or len(touch) < 2:
        touch = [None, None]
    else:
        touch = [v if isinstance(v, (int, float)) and math.isfinite(v) else None
                 for v in touch[:2]]
    rate = sample.get("rate")
    if not isinstance(rate, (int, float)) or not math.isfinite(rate):
        rate = None
    return {
        "timestamp": sample.get("timestamp"),
        "state": str(sample.get("state", "unknown")),
        "rate": rate,
        "buttons": [str(v) for v in sample.get("buttons", [])],
        "touch": touch,
        "gyro": _vector(sample.get("gyro")),
        "accel": _vector(sample.get("accel")),
    }


def summarize_samples(samples):
    """Summarise sampled telemetry without treating UI update pauses as BLE packet loss."""
    cleaned = [_clean_sample(sample) for sample in samples]
    timestamps = [item["timestamp"] for item in cleaned
                  if isinstance(item["timestamp"], (int, float))
                  and math.isfinite(item["timestamp"])]
    timestamps.sort()
    intervals = [(b - a) * 1000 for a, b in zip(timestamps, timestamps[1:]) if b > a]
    input_timestamps = [item["timestamp"] for item in cleaned
                        if isinstance(item["timestamp"], (int, float))
                        and math.isfinite(item["timestamp"])]
    backwards = sum(1 for a, b in zip(input_timestamps, input_timestamps[1:]) if b < a)
    duplicates = sum(1 for a, b in zip(input_timestamps, input_timestamps[1:]) if b == a)
    long_pauses = [gap for gap in intervals if gap > 1000]
    button_events = []
    previous_buttons = set()
    for item in cleaned:
        current_buttons = set(item["buttons"])
        timestamp = item["timestamp"]
        for button in sorted(current_buttons - previous_buttons):
            button_events.append({"timestamp": timestamp, "button": button, "event": "pressed"})
        for button in sorted(previous_buttons - current_buttons):
            button_events.append({"timestamp": timestamp, "button": button, "event": "released"})
        previous_buttons = current_buttons
    sensor_stats = {}
    for field in ("gyro", "accel"):
        axes = {}
        for index, axis in enumerate("xyz"):
            values = [item[field][index] for item in cleaned
                      if item[field][index] is not None]
            if values:
                average = sum(values) / len(values)
                variance = sum((value - average) ** 2 for value in values) / len(values)
                axes[axis] = {
                    "samples": len(values),
                    "min": min(values),
                    "max": max(values),
                    "mean": average,
                    "population_stddev": math.sqrt(variance),
                }
            else:
                axes[axis] = {"samples": 0, "min": None, "max": None,
                              "mean": None, "population_stddev": None}
        sensor_stats[field] = axes
    return {
        "sampled_duration_seconds": round(timestamps[-1] - timestamps[0], 3)
            if len(timestamps) >= 2 else 0,
        "sample_interval_ms": {
            "count": len(intervals),
            "mean": round(sum(intervals) / len(intervals), 3) if intervals else None,
            "max": round(max(intervals), 3) if intervals else None,
        },
        "data_quality": {
            "samples_total": len(cleaned),
            "timestamps_valid": len(input_timestamps),
            "timestamps_invalid": len(cleaned) - len(input_timestamps),
            "out_of_order_timestamp_steps": backwards,
            "duplicate_timestamp_steps": duplicates,
            "desktop_update_pauses_over_1s": len(long_pauses),
            "longest_desktop_update_pause_ms": round(max(long_pauses), 3) if long_pauses else None,
            "note": "These checks describe retained desktop samples only. A pause or timestamp anomaly is not proof of BLE packet loss.",
        },
        "sensors_raw_counts": sensor_stats,
        "observed_button_events": button_events,
        "interpretation": (
            "Intervals describe desktop status updates, not individual BLE packets. "
            "Long pauses may reflect coalescing or scheduling and are not proof of packet loss."
        ),
    }


def render_session_json(samples, started_at=None, observed_updates=None, button_counts=None):
    """Return a JSON report without Bluetooth addresses or other device identifiers."""
    cleaned = [_clean_sample(sample) for sample in samples]
    payload = {
        "format": "gvr-control-deck-session-v1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "started_at": started_at,
        "observed_updates": observed_updates if observed_updates is not None else len(cleaned),
        "captured_samples": len(cleaned),
        "dropped_older_samples": max(0, (observed_updates or len(cleaned)) - len(cleaned)),
        "button_presses": dict(button_counts or {}),
        "summary": summarize_samples(cleaned),
        "samples": cleaned,
        "notes": [
            "Only the latest 600 status samples are retained by the desktop monitor.",
            "Sensor values are raw counts; units and axis orientation may be unverified.",
            "Status updates may be coalesced and are not a lossless BLE packet recording.",
            "Bluetooth addresses are intentionally excluded.",
        ],
    }
    return json.dumps(payload, indent=2, allow_nan=False)


def render_session_csv(samples):
    """Return a flat CSV suitable for spreadsheet and plotting tools."""
    output = io.StringIO(newline="")
    fields = ["timestamp", "state", "rate", "buttons", "touch_x", "touch_y",
              "gyro_x", "gyro_y", "gyro_z", "accel_x", "accel_y", "accel_z"]
    writer = csv.DictWriter(output, fieldnames=fields)
    writer.writeheader()
    for sample in samples:
        item = _clean_sample(sample)
        row = {
            "timestamp": item["timestamp"],
            "state": item["state"],
            "rate": item["rate"],
            "buttons": "|".join(item["buttons"]),
            "touch_x": item["touch"][0],
            "touch_y": item["touch"][1],
        }
        for prefix in ("gyro", "accel"):
            for axis, value in zip("xyz", item[prefix]):
                row[f"{prefix}_{axis}"] = value
        writer.writerow(row)
    return output.getvalue()
