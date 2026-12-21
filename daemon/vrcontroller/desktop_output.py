"""Run the existing optional desktop input backend in the daemon process.

The bundled control center owns the settings format. No HTTP server or UI is
started by importing its output routines.
"""
import logging
import sys
import time
from pathlib import Path

log = logging.getLogger("vrcontroller")


class DesktopOutput:
    def __init__(self):
        root = Path(__file__).resolve().parents[2]
        self.backend = None
        self.release_token = None
        self.error = None
        self.next_retry = 0
        self.next_gyro_retry = 0
        self.next_keyboard_retry = 0
        if not (root / "app" / "server.py").is_file():
            self.error = "Desktop input backend is not installed."
            return
        try:
            if str(root) not in sys.path:
                sys.path.insert(0, str(root))
            from app import server
            self.backend = server
        except (ImportError, OSError) as exc:
            self.error = str(exc)
            log.warning("Desktop input backend unavailable: %s", exc)

    @property
    def available(self):
        return self.backend is not None

    def feed(self, packet):
        if not self.backend:
            return
        now = time.monotonic()
        if now < self.next_retry:
            return
        backend = self.backend
        try:
            settings = backend.read_cached_json(backend.SETTINGS, backend.DEFAULTS)
            token = settings.get("keyboard_release_token")
            if token != self.release_token:
                self.release_token = token
                with backend.keyboard_lock:
                    if backend.keyboard_device is not None:
                        from evdev import ecodes
                        for key in backend.keyboard_active_keys | backend.keyboard_toggled_keys:
                            backend.keyboard_device.write(ecodes.EV_KEY, getattr(ecodes, key), 0)
                        backend.keyboard_device.syn()
                    backend.keyboard_active_keys = set()
                    backend.keyboard_toggled_keys = set()
                    backend.keyboard_suspended = True
            snapshot = {"packet": {
                "buttons": sorted(packet.buttons),
                "imu": [{"t": s.timestamp, "gyro": s.gyro} for s in packet.imu],
            }}
            with backend.output_lock:
                gyro_enabled = settings.get("air_mouse", {}).get("enabled")
                keyboard_enabled = settings.get("keyboard", {}).get("enabled")
                if ((gyro_enabled or backend.gyro_device is not None or backend.gyro_output.get("error"))
                        and (not gyro_enabled or now >= self.next_gyro_retry)):
                    backend._gyro_output_update(snapshot)
                    self.next_gyro_retry = now + 2 if backend.gyro_output.get("error") else 0
                if ((keyboard_enabled or backend.keyboard_device is not None or backend.keyboard_output_error)
                        and (not keyboard_enabled or now >= self.next_keyboard_retry)):
                    backend._keyboard_output_update(snapshot)
                    self.next_keyboard_retry = now + 2 if backend.keyboard_output_error else 0
            self.error = None
        except Exception as exc:
            message = str(exc)
            if message != self.error:
                log.warning("Optional desktop output failed: %s", message)
            self.error = message
            self.next_retry = now + 2
            self.release()

    def release(self):
        if self.backend:
            self.backend.release_virtual_inputs()

    def status(self):
        if not self.backend:
            return {"available": False, "error": self.error}
        return {"available": True, "gyro": dict(self.backend.gyro_output),
                "keyboard_active": sorted(self.backend.keyboard_active_keys),
                "keyboard_error": self.backend.keyboard_output_error, "error": self.error}
