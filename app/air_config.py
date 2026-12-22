"""Shared validation for persisted air-mouse settings."""
import math

AIR_DEFAULTS = {"enabled": False, "sensitivity": 1., "x_sensitivity": 1., "y_sensitivity": 1.,
                "smoothing": .15, "deadzone": 12., "response_curve": 1., "max_speed": 1800.,
                "invert_x": False, "invert_y": False, "horizontal_axis": "z", "vertical_axis": "x",
                "clutch_button": "none"}


def validate_air(values, allow_extra=False):
    limits = {"sensitivity": (.05, 10), "x_sensitivity": (.05, 10), "y_sensitivity": (.05, 10),
              "smoothing": (0, .95), "deadzone": (0, 80), "response_curve": (.5, 2.5),
              "max_speed": (100, 6000)}
    if not allow_extra and set(values) - set(AIR_DEFAULTS) - {"mouse_buttons"}:
        raise ValueError("Unknown air-mouse setting")
    for key, (low, high) in limits.items():
        if key in values:
            value = values[key]
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not low <= value <= high or not math.isfinite(value)):
                raise ValueError(f"{key} must be between {low} and {high}")
    for key in ("horizontal_axis", "vertical_axis"):
        if key in values and values[key] not in ("x", "y", "z"):
            raise ValueError(f"Invalid {key}")
    if values.get("clutch_button", "none") not in (
            "none", "trigger", "click", "home", "back", "vol_up", "vol_down"):
        raise ValueError("Invalid clutch_button")
    for key in ("enabled", "invert_x", "invert_y"):
        if key in values and not isinstance(values[key], bool):
            raise ValueError(f"{key} must be boolean")
    if "mouse_buttons" in values:
        buttons = values["mouse_buttons"]
        if not isinstance(buttons, dict) or any(
                key not in ("trigger", "click", "home", "back", "vol_up", "vol_down")
                or value not in ("BTN_LEFT", "BTN_RIGHT", "BTN_MIDDLE", "DISABLED")
                for key, value in buttons.items()):
            raise ValueError("Invalid air-mouse button mapping")

