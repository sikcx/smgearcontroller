"""Opt-in passive notification session for the Gear VR controller.

This module connects only after an explicit dashboard request. It subscribes to
the documented data characteristic but deliberately sends no GATT writes:
the stream-start handshake and packet layout still need hardware validation.
"""
from __future__ import annotations

import asyncio
import threading
import time
from collections import deque
from typing import Any

try:
    from .protocol import decode_notification
except ImportError:  # direct `python app/server.py` launch mode
    from protocol import decode_notification

SERVICE_UUID = "4f63756c-7573-2054-6872-65656d6f7465"
DATA_CHARACTERISTIC_UUID = "c8c51726-81bc-483b-a052-f7a14ea3d281"


class BleSession:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._client: Any = None
        self._address: str | None = None
        self._state = "disconnected"
        self._error: str | None = None
        self._packet_count = 0
        self._last_packet_at: float | None = None
        self._last_telemetry: dict[str, Any] | None = None
        self._history: deque[dict[str, Any]] = deque(maxlen=600)
        self._connected_at: float | None = None

    def _ensure_loop(self) -> asyncio.AbstractEventLoop:
        with self._lock:
            if self._loop and self._loop.is_running():
                return self._loop
            ready = threading.Event()

            def runner() -> None:
                loop = asyncio.new_event_loop()
                asyncio.set_event_loop(loop)
                with self._lock:
                    self._loop = loop
                ready.set()
                loop.run_forever()
                pending = asyncio.all_tasks(loop)
                for task in pending:
                    task.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.close()

            self._thread = threading.Thread(target=runner, name="gearvr-ble", daemon=True)
            self._thread.start()
        if not ready.wait(timeout=3):
            raise RuntimeError("BLE event loop did not start")
        assert self._loop is not None
        return self._loop

    def connect(self, address: str) -> dict[str, Any]:
        address = str(address).strip()
        if not address or len(address) > 64:
            raise ValueError("A valid Bluetooth address is required")
        loop = self._ensure_loop()
        future = asyncio.run_coroutine_threadsafe(self._connect(address), loop)
        return future.result(timeout=20)

    async def _connect(self, address: str) -> dict[str, Any]:
        from bleak import BleakClient

        with self._lock:
            if self._client and self._client.is_connected:
                if self._address == address:
                    return self.snapshot()
                await self._disconnect()
            self._state = "connecting"
            self._error = None
            self._packet_count = 0
            self._last_telemetry = None
            self._last_packet_at = None
            self._connected_at = None
            self._history.clear()

        def disconnected(_client: Any) -> None:
            with self._lock:
                self._state = "disconnected"
                self._client = None
                self._address = None
                self._connected_at = None

        client = BleakClient(address, disconnected_callback=disconnected)
        try:
            await client.connect()
            if not client.is_connected:
                raise RuntimeError("Bluetooth connection did not complete")
            await client.start_notify(DATA_CHARACTERISTIC_UUID, self._on_notification)
            with self._lock:
                self._client = client
                self._address = address
                self._state = "connected_listening"
                self._connected_at = time.time()
            return self.snapshot()
        except Exception as exc:
            try:
                if client.is_connected:
                    await client.disconnect()
            except Exception:
                pass
            with self._lock:
                self._state = "error"
                self._error = str(exc)
                self._client = None
                self._address = None
            raise

    def _on_notification(self, _sender: Any, data: bytearray) -> None:
        try:
            decoded = decode_notification(data)
            with self._lock:
                self._packet_count += 1
                self._last_packet_at = time.time()
                self._last_telemetry = decoded
                self._history.append({'at': self._last_packet_at, 'telemetry': decoded})
                self._error = None
        except Exception as exc:
            with self._lock:
                self._error = f"Notification decode: {exc}"

    def disconnect(self) -> dict[str, Any]:
        with self._lock:
            loop = self._loop
        if loop and loop.is_running():
            future = asyncio.run_coroutine_threadsafe(self._disconnect(), loop)
            return future.result(timeout=10)
        with self._lock:
            self._state = "disconnected"
            self._client = None
            self._address = None
            self._connected_at = None
        return self.snapshot()

    async def _disconnect(self) -> None:
        with self._lock:
            client = self._client
        if client:
            try:
                if client.is_connected:
                    await client.stop_notify(DATA_CHARACTERISTIC_UUID)
                    await client.disconnect()
            finally:
                with self._lock:
                    self._client = None
                    self._address = None
                    self._state = "disconnected"
                    self._connected_at = None

    def history(self, limit: int = 300) -> list[dict[str, Any]]:
        limit = max(1, min(int(limit), 600))
        with self._lock:
            return list(self._history)[-limit:]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "state": self._state,
                "address": self._address,
                "packet_count": self._packet_count,
                "last_packet_at": self._last_packet_at,
                "telemetry": self._last_telemetry,
                "error": self._error,
                "writes_sent": 0,
                "stream_start_command_sent": False,
                "connected_at": self._connected_at,
                "uptime_seconds": max(0, time.time() - self._connected_at) if self._connected_at else 0,
                "packets_per_second": (self._packet_count / max(1, time.time() - self._connected_at)) if self._connected_at else 0,
                "history_size": len(self._history),
            }


session = BleSession()
