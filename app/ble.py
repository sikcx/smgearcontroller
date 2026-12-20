"""Optional BLE discovery helpers for Samsung Gear VR controllers.

Discovery is passive: this module does not pair, connect, write GATT
characteristics, or start the controller's notification stream.
"""
from __future__ import annotations

import asyncio
from typing import Any

OCULUS_REMOTE_SERVICE = "4f63756c-7573-2054-6872-65656d6f7465"
TARGET_HINTS = ("et-yo324", "sm-r324", "gear vr", "oculus")


def is_likely_controller(name: str | None, service_uuids: list[str] | None) -> bool:
    label = (name or "").casefold()
    if any(hint in label for hint in TARGET_HINTS):
        return True
    return any(
        str(uuid).casefold() == OCULUS_REMOTE_SERVICE
        for uuid in (service_uuids or [])
    )


def _device_row(device: Any, advertisement: Any) -> dict[str, Any]:
    name = getattr(advertisement, "local_name", None) or getattr(device, "name", None) or "Unknown device"
    service_uuids = list(getattr(advertisement, "service_uuids", None) or [])
    rssi = getattr(advertisement, "rssi", None)
    return {
        "mac": getattr(device, "address", ""),
        "name": name,
        "rssi": rssi,
        "service_uuids": service_uuids,
        "likely_et_yo324": is_likely_controller(name, service_uuids),
        "transport": "BLE",
    }


async def scan_ble(timeout: float = 6.0) -> list[dict[str, Any]]:
    """Perform a passive BLE scan and return nearby devices.

    Bleak is an optional dependency. ImportError is intentionally allowed to
    propagate so the caller can present a clear install/fallback message.
    """
    from bleak import BleakScanner

    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    rows = []
    for device, advertisement in found.values():
        rows.append(_device_row(device, advertisement))
    rows.sort(key=lambda row: (not row["likely_et_yo324"], row["name"].casefold()))
    return rows


def scan_ble_sync(timeout: float = 6.0) -> list[dict[str, Any]]:
    """Synchronous wrapper for the dashboard's worker thread."""
    return asyncio.run(scan_ble(timeout=timeout))
