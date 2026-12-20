"""Pure ET-YO324 notification decoder.

Field layout is based on public reverse-engineering notes and remains provisional
until verified against captures from the target controller firmware.
"""
from __future__ import annotations

import struct
from typing import Any

PACKET_SIZE = 60

BUTTONS = {
    "trigger": 0x01,
    "home": 0x02,
    "back": 0x04,
    "touchpad_click": 0x08,
    "volume_up": 0x10,
    "volume_down": 0x20,
}


class PacketDecodeError(ValueError):
    """Raised when a notification cannot be decoded safely."""


def _signed_sample(packet: bytes, offset: int) -> dict[str, Any]:
    # Each documented 16-byte sample is a uint32 timestamp followed by six
    # signed 16-bit sensor values. Units/scales are intentionally not guessed.
    timestamp, ax, ay, az, gx, gy, gz = struct.unpack_from("<I6h", packet, offset)
    return {
        "timestamp_raw": timestamp,
        "accelerometer_raw": {"x": ax, "y": ay, "z": az},
        "gyroscope_raw": {"x": gx, "y": gy, "z": gz},
    }


def decode_notification(payload: bytes | bytearray | memoryview) -> dict[str, Any]:
    """Decode one documented 60-byte notification into raw, unitless values.

    The decoder deliberately preserves raw touchpad coordinate bytes and
    sensor counts. Firmware-specific scaling and coordinate packing need
    confirmation from real captures before being exposed as physical units.
    """
    packet = bytes(payload)
    if len(packet) != PACKET_SIZE:
        raise PacketDecodeError(
            f"Expected {PACKET_SIZE}-byte notification, received {len(packet)}"
        )

    samples = [_signed_sample(packet, offset) for offset in (0, 16, 32)]
    mx, my, mz = struct.unpack_from("<3h", packet, 48)
    touch_state, touch_x_raw, touch_y_raw = packet[54:57]
    temperature_raw = packet[57]
    button_mask = packet[58]
    battery_raw = packet[59]

    return {
        "packet_size": len(packet),
        "samples": samples,
        "magnetometer_raw": {"x": mx, "y": my, "z": mz},
        "touchpad": {
            "state_raw": touch_state,
            "x_raw": touch_x_raw,
            "y_raw": touch_y_raw,
        },
        "temperature_raw": temperature_raw,
        "button_mask": button_mask,
        "buttons": {name: bool(button_mask & mask) for name, mask in BUTTONS.items()},
        "unknown_button_bits": button_mask & ~sum(BUTTONS.values()),
        "battery_raw": battery_raw,
        "battery_percent": battery_raw if battery_raw <= 100 else None,
        "raw_hex": packet.hex(),
        "scaling_verified": False,
    }
