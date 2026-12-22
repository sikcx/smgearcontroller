import concurrent.futures
import http.client
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

from app.daemon_control import DaemonControl, process_identity
from app.desktop_client import DesktopClient
from app.gyro_motion import GyroMotion
from daemon.vrcontroller.status import desktop_snapshot
from daemon.vrcontroller.desktop_output import DesktopOutput

ROOT = Path(__file__).resolve().parents[1]


class DesktopLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.ready = self.root / "ready"
        self.code = (
            "import pathlib,signal,sys,time; "
            "p=pathlib.Path(sys.argv[1]); "
            "signal.signal(signal.SIGTERM,lambda *_:(p.unlink(missing_ok=True),sys.exit(0))); "
            "p.touch(); time.sleep(60)"
        )
        self.control = DaemonControl(self.root, lambda: ([sys.executable, "-c", self.code, str(self.ready)], ROOT))
        self.control.reachable = self.ready.exists
        self.control.service_active = lambda: False

    def tearDown(self):
        self.control.stop()
        self.temp.cleanup()

    def test_ui_exit_and_reopen_leave_daemon_running(self):
        # Start from a separate short-lived process, like the desktop helper.
        code = """
import sys
from pathlib import Path
from app.daemon_control import DaemonControl
root, code = Path(sys.argv[1]), sys.argv[2]
ready = root / 'ready'
c = DaemonControl(root, lambda: ([sys.executable, '-c', code, str(ready)], Path.cwd()))
c.reachable = ready.exists
c.service_active = lambda: False
print(c.start())
"""
        subprocess.run([sys.executable, "-c", code, str(self.root), self.code],
                       cwd=ROOT, check=True, capture_output=True, timeout=15)
        record = self.control.record()
        self.assertIsNotNone(record)
        self.assertTrue(self.ready.exists())
        client = DesktopClient(Mock(), Mock())
        with patch.object(DaemonControl, "stop") as stop, patch.object(DaemonControl, "restart") as restart:
            client.close()
            reopened = DesktopClient(Mock(), Mock())
            reopened.close()
            stop.assert_not_called()
            restart.assert_not_called()
        self.assertEqual(self.control.record(), record)
        self.assertEqual(process_identity(record["pid"]), record["start"])

    def test_concurrent_start_creates_one_process(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda _: self.control.start(), range(12)))
        self.assertTrue(all(r["ok"] for r in results))
        self.assertTrue(self.ready.exists())
        self.assertIsNotNone(self.control.record())

    def test_external_service_cannot_be_stopped_or_adopted(self):
        self.control.service_active = lambda: True
        self.assertTrue(self.control.start()["ok"])
        self.assertEqual(self.control.status()["owner"], "systemd")
        self.assertFalse(self.control.stop()["ok"])
        self.assertFalse(self.control.restart()["ok"])
        self.assertIsNone(self.control.record())

    def test_crashed_daemon_is_detected_and_can_be_started_explicitly(self):
        self.assertTrue(self.control.start()["ok"])
        pid = self.control.record()["pid"]
        os.kill(pid, 9)
        for _ in range(100):
            if self.control.record() is None:
                break
            time.sleep(.02)
        self.ready.unlink(missing_ok=True)
        self.assertIsNone(self.control.record())
        self.assertTrue(self.control.start()["ok"])
        self.assertNotEqual(self.control.record()["pid"], pid)

    def test_external_instance_lock_prevents_start(self):
        self.control.instance_locked = lambda: True
        self.assertTrue(self.control.start()["ok"])
        self.assertFalse(self.control.stop()["ok"])
        self.assertIsNone(self.control.record())


class DesktopBackendTests(unittest.TestCase):
    def test_invalid_backup_does_not_replace_settings(self):
        from app import server
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            settings = root / "settings.json"
            settings.write_text('{"existing": true}')
            with patch.multiple(server, SETTINGS=settings, PROFILES=root / "profiles.json",
                                CALIBRATION=root / "calibration.json", CONFIG_TOML=root / "config.toml"):
                for changes in ({"settings": {"air_mouse": {"sensitivity": -1}}},
                                {"daemon_config": "[pointer]\nspeed = -1\n"}):
                    data = {"format": "gearvr-control-center-backup-v1", "settings": {},
                            "profiles": {}, "calibration": {}, **changes}
                    body = json.dumps(data).encode()
                    handler = server.Handler.__new__(server.Handler)
                    handler.path = "/api/import"
                    handler.headers = {"Content-Length": str(len(body))}
                    handler.rfile = io.BytesIO(body)
                    handler.send_json = Mock()
                    handler.do_POST()
                    self.assertFalse(handler.send_json.call_args.args[0]["ok"])
                    self.assertEqual(settings.read_text(), '{"existing": true}')
                    self.assertFalse((root / "profiles.json").exists())

    def test_corrupt_settings_release_outputs_and_report_error(self):
        from app import server
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "settings.json"
            settings.write_text('{"air_mouse":')
            output = DesktopOutput()
            with patch.object(server, "SETTINGS", settings), \
                 patch.object(output, "release") as release, \
                 patch("daemon.vrcontroller.desktop_output.time.monotonic", side_effect=[10, 10.1]):
                output.feed(Mock())
                output.feed(Mock())
                release.assert_called_once()
                self.assertIn("settings.json", output.status()["error"])
            self.assertEqual(settings.read_text(), '{"air_mouse":')

    def test_browser_and_desktop_settings_updates_do_not_overwrite_each_other(self):
        from app import desktop_client as dc, server
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text("{}")
            def browser_update():
                for _ in range(20):
                    body = json.dumps({"keyboard": {"enabled": True, "bindings": {}}}).encode()
                    handler = server.Handler.__new__(server.Handler)
                    handler.path = "/api/settings"
                    handler.headers = {"Content-Length": str(len(body))}
                    handler.rfile = io.BytesIO(body)
                    handler.send_json = Mock()
                    handler.do_POST()
                    self.assertTrue(handler.send_json.call_args.args[0]["ok"])
            def desktop_update():
                for _ in range(20):
                    dc.save_air({"sensitivity": 2})
            with patch.object(dc, "SETTINGS", path), patch.object(server, "SETTINGS", path):
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                    futures = [pool.submit(browser_update), pool.submit(desktop_update)]
                    for future in futures:
                        future.result(timeout=10)
            settings = json.loads(path.read_text())
            self.assertTrue(settings["keyboard"]["enabled"])
            self.assertEqual(settings["air_mouse"]["sensitivity"], 2)

    def test_malformed_settings_are_not_overwritten(self):
        from app import desktop_client as dc
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "settings.json"
            for contents in ('{"keyboard":', '[]', '{"air_mouse": null}'):
                settings.write_text(contents)
                with patch.object(dc, "SETTINGS", settings):
                    with self.assertRaises(ValueError):
                        dc.load_air()
                    with self.assertRaises(ValueError):
                        dc.save_air({"sensitivity": 2})
                self.assertEqual(settings.read_text(), contents)

    def test_interrupted_status_stream_reports_error(self):
        error = Mock()
        client = DesktopClient(Mock(), error)
        with patch.object(DaemonControl, "status", return_value={"owner": "managed"}), \
             patch.object(DaemonControl, "last_error", return_value=None), \
             patch("app.desktop_client.stream_frames", side_effect=http.client.IncompleteRead(b"")), \
             patch.object(client.closed, "wait", return_value=True):
            client.monitor()
        error.assert_called_once()

    def test_output_failure_retries_without_spinning(self):
        output = DesktopOutput()
        backend = Mock()
        backend.read_cached_json.return_value = {"air_mouse": {"enabled": True}}
        backend.gyro_device = backend.keyboard_device = None
        backend.gyro_output = {"error": "uinput unavailable"}
        backend.keyboard_output_error = None
        backend.output_lock = threading.RLock()
        output.backend = backend
        packet = Mock(buttons=set(), imu=[])
        with patch("daemon.vrcontroller.desktop_output.time.monotonic", side_effect=[10, 10.1, 12.1]):
            for _ in range(3):
                output.feed(packet)
        self.assertEqual(backend._gyro_output_update.call_count, 2)

    def test_passive_browser_session_blocks_daemon_start(self):
        from app.ble_lease import PassiveSessionLease
        with tempfile.TemporaryDirectory() as directory:
            control = DaemonControl(directory)
            lease = PassiveSessionLease(Path(directory) / "daemon.lock")
            lease.acquire()
            try:
                self.assertTrue(control.instance_locked())
                other = PassiveSessionLease(Path(directory) / "daemon.lock")
                with self.assertRaises(RuntimeError):
                    other.acquire()
            finally:
                lease.release()
            self.assertFalse(control.instance_locked())

    def test_daemon_output_continues_after_window_closes(self):
        from types import SimpleNamespace
        from evdev import ecodes
        from app import server

        mouse = Mock()
        mouse.device = None
        settings = {"air_mouse": {"enabled": True, "smoothing": 0, "deadzone": 0,
                                  "mouse_buttons": {"trigger": "BTN_LEFT"}}}
        output = DesktopOutput()
        with patch.multiple(server, gyro_device=None, gyro_active_buttons=set(),
                            gyro_previous_buttons=set(), gyro_motion=GyroMotion()), \
             patch.object(server, "read_cached_json", side_effect=lambda path, default:
                          settings if path == server.SETTINGS else {}), \
             patch("evdev.UInput", return_value=mouse):
            try:
                samples = [SimpleNamespace(timestamp=i * 4800, gyro=(0, 0, 1000)) for i in range(3)]
                packet = SimpleNamespace(buttons={"trigger"}, imu=samples)
                output.feed(packet)
                DesktopClient(Mock(), Mock()).close()
                output.feed(packet)
                packet.imu = [SimpleNamespace(timestamp=i * 4800, gyro=(0, 0, 1000)) for i in range(3, 6)]
                output.feed(packet)
                mouse.write.assert_any_call(ecodes.EV_KEY, ecodes.BTN_LEFT, 1)
                self.assertTrue(any(c.args[:2] == (ecodes.EV_REL, ecodes.REL_X)
                                    for c in mouse.write.call_args_list))
                output.release()
                mouse.write.assert_any_call(ecodes.EV_KEY, ecodes.BTN_LEFT, 0)
            finally:
                output.release()

    def test_browser_does_not_duplicate_daemon_outputs(self):
        from app import server
        stop = threading.Event()
        def lines():
            yield b'data: {"state":"connected","packet":{"raw":"123"},"desktop_output":{"available":true}}\n'
            stop.set()
        response = MagicMock()
        response.__enter__.return_value = response
        response.__iter__.side_effect = lines
        with patch.object(server, "reader_stop", stop), \
             patch.object(server.urllib.request, "urlopen", return_value=response), \
             patch.object(server, "_gyro_output_update") as gyro, \
             patch.object(server, "_keyboard_output_update") as keyboard, \
             patch.object(server, "release_virtual_inputs"):
            server._upstream_reader()
            gyro.assert_not_called()
            keyboard.assert_not_called()

    def test_monitor_close_never_controls_daemon(self):
        client = DesktopClient(Mock(), Mock())
        with patch.object(DaemonControl, "start") as start, patch.object(DaemonControl, "stop") as stop:
            client.close()
            start.assert_not_called()
            stop.assert_not_called()

    def test_stream_snapshot_is_small_and_keeps_latest_imu(self):
        daemon = Mock()
        daemon.snapshot.return_value = {"state": "connected", "rate": 68, "packet": {
            "buttons": ["trigger"], "imu": [{"t": 1}, {"t": 2}], "raw": "unused"}}
        frame = desktop_snapshot(daemon)
        self.assertEqual(frame["imu"], [{"t": 2}])
        self.assertEqual(frame["buttons"], ["trigger"])
        self.assertNotIn("raw", frame)

    def test_output_uses_existing_backend_and_releases(self):
        output = DesktopOutput()
        backend = Mock()
        backend.read_cached_json.return_value = {"air_mouse": {"enabled": True}, "keyboard": {"enabled": True}}
        backend.keyboard_device = backend.gyro_device = None
        backend.gyro_output = {"error": None}
        backend.keyboard_output_error = None
        backend.output_lock = __import__("threading").RLock()
        output.backend, output.release_token = backend, None
        packet = Mock(buttons={"trigger"}, imu=[Mock(timestamp=10, gyro=(1, 2, 3))])
        output.feed(packet)
        backend._gyro_output_update.assert_called_once()
        backend._keyboard_output_update.assert_called_once()
        output.release()
        backend.release_virtual_inputs.assert_called_once()

    def test_saved_air_settings_validate_and_preserve_other_settings(self):
        from app import desktop_client as dc
        with tempfile.TemporaryDirectory() as directory:
            settings = Path(directory) / "settings.json"
            settings.write_text(json.dumps({"keyboard": {"enabled": True}}))
            with patch.object(dc, "SETTINGS", settings):
                dc.save_air({"sensitivity": 2.0, "invert_x": True})
                self.assertEqual(dc.load_air()["sensitivity"], 2.0)
                self.assertTrue(json.loads(settings.read_text())["keyboard"]["enabled"])
                before = settings.read_text()
                for invalid in ({"sensitivity": float("nan")}, {"horizontal_axis": "q"},
                                {"enabled": "yes"}, {"max_speed": 99999}):
                    with self.assertRaises(ValueError):
                        dc.save_air(invalid)
                    self.assertEqual(settings.read_text(), before)

    def test_calibration_history_keeps_recent_snapshots_and_restores_selected(self):
        from app import desktop_client as dc
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.object(dc, "CALIBRATION", root / "calibration.json"), \
                 patch.object(dc, "CALIBRATION_HISTORY", root / "history.json"):
                for base in range(1, 13):
                    samples = [
                        {"timestamp_raw": i, "gyroscope_raw": {
                            "x": base, "y": base + 1, "z": base + 2},
                         "accelerometer_raw": {"x": 10, "y": 20, "z": 30}}
                        for i in range(12)
                    ]
                    dc.save_calibration(samples)
                history = dc.load_calibration_history()
                self.assertEqual(len(history), dc.CALIBRATION_HISTORY_LIMIT)
                self.assertEqual(history[0]["gyroscope_offset"]["x"], 12)
                self.assertEqual(history[-1]["gyroscope_offset"]["x"], 3)
                restored = dc.restore_calibration_snapshot(9)
                self.assertEqual(restored["gyroscope_offset"]["x"], 3)
                active = json.loads((root / "calibration.json").read_text())
                self.assertEqual(active["gyroscope_offset"]["x"], 1)

    def test_calibration_history_rejects_invalid_restore_index_and_corrupt_data(self):
        from app import desktop_client as dc
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            history = root / "history.json"
            active = root / "calibration.json"
            with patch.object(dc, "CALIBRATION_HISTORY", history), \
                 patch.object(dc, "CALIBRATION", active):
                with self.assertRaises(ValueError):
                    dc.restore_calibration_snapshot(0)
                history.write_text(json.dumps({"snapshots": [{
                    "samples": 12, "gyroscope_offset": {"x": 0, "y": 0, "z": float("nan")},
                    "accelerometer_offset": {"x": 0, "y": 0, "z": 0}}]}))
                with self.assertRaises(ValueError):
                    dc.load_calibration_history()
                self.assertFalse(active.exists())
                history.write_text(json.dumps({"snapshots": [{
                    "samples": True, "updated": 1,
                    "gyroscope_offset": {"x": 0, "y": 0, "z": 0},
                    "accelerometer_offset": {"x": 0, "y": 0, "z": 0},
                    "stationary_quality": {}}]}))
                with self.assertRaises(ValueError):
                    dc.load_calibration_history()

