"""Read-only controller health insights derived from already-observed telemetry."""
from __future__ import annotations

import math
import statistics
import time
from datetime import datetime, timezone


def _number(value):
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _vector(value):
    return (isinstance(value, (list, tuple)) and len(value) >= 3
            and all(_number(item) for item in value[:3]))


def _percent(value):
    return max(0.0, min(100.0, float(value)))


def build_controller_report(frame, samples=(), calibration=None, now=None):
    """Return 30 bounded, read-only diagnostics; never opens hardware or emits input."""
    frame = frame if isinstance(frame, dict) else {}
    samples = list(samples)[-600:]
    calibration = calibration if isinstance(calibration, dict) else {}
    now = time.time() if now is None else float(now)
    state = str(frame.get("state", "unknown"))
    rate = frame.get("rate")
    battery = frame.get("battery")
    touch = frame.get("touch")
    buttons_present = isinstance(frame.get("buttons"), (list, tuple, set))
    buttons = frame.get("buttons") if buttons_present else []
    imu = (frame.get("imu") or [{}])[-1]
    gyro = imu.get("gyro") if isinstance(imu, dict) else None
    accel = imu.get("accel") if isinstance(imu, dict) else None
    timestamps = [item.get("timestamp") for item in samples
                  if isinstance(item, dict) and _number(item.get("timestamp"))]
    gaps = [b - a for a, b in zip(timestamps, timestamps[1:]) if b > a]
    recent = samples[-60:]
    gyros = [item.get("gyro") for item in recent
             if isinstance(item, dict) and _vector(item.get("gyro"))]
    accels = [item.get("accel") for item in recent
              if isinstance(item, dict) and _vector(item.get("accel"))]
    gyro_sigma = (statistics.pstdev([v[i] for v in gyros]) for i in range(3)) if gyros else None
    accel_sigma = (statistics.pstdev([v[i] for v in accels]) for i in range(3)) if accels else None
    gyro_sigma_values = list(gyro_sigma) if gyro_sigma else []
    accel_sigma_values = list(accel_sigma) if accel_sigma else []
    touch_valid = (isinstance(touch, (list, tuple)) and len(touch) >= 2
                   and all(_number(v) and 0 <= v <= 1023 for v in touch[:2]))
    timestamp = calibration.get("updated")
    calibration_age = ((now - timestamp) / 86400
                       if _number(timestamp) and 0 <= now - timestamp else None)
    quality = calibration.get("stationary_quality")
    gyro_quality = (quality.get("gyroscope_raw") if isinstance(quality, dict) else None)
    accel_quality = (quality.get("accelerometer_raw") if isinstance(quality, dict) else None)
    gyro_quality_max = max((axis.get("p90_deviation", 0) for axis in gyro_quality.values()
                            if isinstance(axis, dict) and _number(axis.get("p90_deviation"))),
                           default=None) if isinstance(gyro_quality, dict) else None
    accel_quality_max = max((axis.get("p90_deviation", 0) for axis in accel_quality.values()
                             if isinstance(axis, dict) and _number(axis.get("p90_deviation"))),
                            default=None) if isinstance(accel_quality, dict) else None
    touch_points = [item.get("touch") for item in recent
                    if isinstance(item, dict) and isinstance(item.get("touch"), (list, tuple))
                    and len(item["touch"]) >= 2
                    and all(_number(v) and 0 <= v <= 1023 for v in item["touch"][:2])]
    tx = [v[0] for v in touch_points]
    ty = [v[1] for v in touch_points]
    gyro_magnitude = math.sqrt(sum(v * v for v in gyro[:3])) if _vector(gyro) else None
    accel_magnitude = math.sqrt(sum(v * v for v in accel[:3])) if _vector(accel) else None
    return {
        # Connection and stream (1–10)
        "connection_state": state,
        "stream_freshness": ("fresh" if _number(frame.get("stream_age_seconds"))
                             and frame["stream_age_seconds"] <= 3 else "unknown_or_stale"),
        "reported_update_rate_hz": float(rate) if _number(rate) and rate >= 0 else None,
        "average_sample_gap_ms": statistics.mean(gaps) * 1000 if gaps else None,
        "maximum_sample_gap_ms": max(gaps) * 1000 if gaps else None,
        "sample_timing_jitter_ms": statistics.pstdev(gaps) * 1000 if len(gaps) > 1 else None,
        "observed_samples": len(samples),
        "sample_window_seconds": timestamps[-1] - timestamps[0] if len(timestamps) > 1 else 0.0,
        "battery_percent": int(battery) if _number(battery) and 0 <= battery <= 100 else None,
        "battery_status": ("low" if _number(battery) and battery < 20 else
                           "normal" if _number(battery) and battery <= 100 else "not_reported"),
        # Touchpad and buttons (11–20)
        "touch_active": touch_valid,
        "touch_x_valid": bool(touch_valid and 0 <= touch[0] <= 1023),
        "touch_y_valid": bool(touch_valid and 0 <= touch[1] <= 1023),
        "touchpad_observed_x_coverage_percent": _percent((max(tx) - min(tx)) / 1023 * 100) if tx else 0.0,
        "touchpad_observed_y_coverage_percent": _percent((max(ty) - min(ty)) / 1023 * 100) if ty else 0.0,
        "touchpad_sample_count": len(touch_points),
        "touchpad_center_distance": (math.hypot(touch[0] - 511.5, touch[1] - 511.5)
                                     if touch_valid else None),
        "pressed_button_count": len(buttons) if isinstance(buttons, (list, tuple, set)) else 0,
        "pressed_buttons": sorted(str(v) for v in buttons) if isinstance(buttons, (list, tuple, set)) else [],
        "input_telemetry_completeness_percent": sum((touch_valid, _vector(gyro), _vector(accel),
                                                      buttons_present)) * 25.0,
        # Sensors and calibration (21–30)
        "gyro_vector_valid": _vector(gyro),
        "accelerometer_vector_valid": _vector(accel),
        "gyro_magnitude_raw": gyro_magnitude,
        "accelerometer_magnitude_raw": accel_magnitude,
        "gyro_noise_sigma_max_raw": max(gyro_sigma_values) if gyro_sigma_values else None,
        "accelerometer_noise_sigma_max_raw": max(accel_sigma_values) if accel_sigma_values else None,
        "calibration_available": bool(calibration.get("gyroscope_offset") and calibration.get("accelerometer_offset")),
        "calibration_age_days": calibration_age,
        "calibration_gyro_p90_max_raw": gyro_quality_max,
        "calibration_accel_p90_max_raw": accel_quality_max,
    }



def assess_controller_health(report):
    """Turn observed report fields into cautious, actionable health findings."""
    report = report if isinstance(report, dict) else {}
    findings = []

    state = str(report.get("connection_state", "unknown")).casefold()
    if state == "connected":
        findings.append({
            "level": "ok", "title": "Controller connection",
            "detail": "The controller is reported as connected."
        })
    elif state in ("disconnected", "offline", "error"):
        findings.append({
            "level": "warning", "title": "Controller connection",
            "detail": "The controller is explicitly reported as disconnected."
        })
    else:
        findings.append({
            "level": "info", "title": "Controller connection",
            "detail": "Connection state has not yet been confirmed."
        })

    freshness = report.get("stream_freshness")
    if freshness == "fresh":
        findings.append({
            "level": "ok", "title": "Telemetry stream",
            "detail": "Recent telemetry has been observed."
        })
    else:
        findings.append({
            "level": "info", "title": "Telemetry stream",
            "detail": "Freshness could not be confirmed; collect live samples before diagnosing sensor issues."
        })

    battery = report.get("battery_status")
    if battery == "low":
        findings.append({
            "level": "warning", "title": "Battery",
            "detail": "Reported battery is below 20%; recharge the controller."
        })
    elif battery == "normal":
        findings.append({
            "level": "ok", "title": "Battery",
            "detail": "Reported battery is within the normal range."
        })
    else:
        findings.append({
            "level": "info", "title": "Battery",
            "detail": "Battery level is not currently available."
        })

    for key, title in (("gyro_vector_valid", "Gyroscope"),
                       ("accelerometer_vector_valid", "Accelerometer")):
        if report.get(key) is True:
            findings.append({
                "level": "ok", "title": title,
                "detail": "A valid three-axis sample is available."
            })
        else:
            findings.append({
                "level": "info", "title": title,
                "detail": "No valid three-axis sample is available in the latest observation."
            })

    if report.get("calibration_available") is True:
        findings.append({
            "level": "ok", "title": "Calibration",
            "detail": "Saved gyro and accelerometer calibration offsets are present."
        })
    else:
        findings.append({
            "level": "info", "title": "Calibration",
            "detail": "No complete saved calibration was found; calibration is optional for basic connection checks."
        })

    warnings = sum(item["level"] == "warning" for item in findings)
    infos = sum(item["level"] == "info" for item in findings)
    overall = "attention" if warnings else "limited_data" if infos else "looks_good"
    return {
        "overall": overall,
        "warning_count": warnings,
        "info_count": infos,
        "findings": findings,
    }
