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
