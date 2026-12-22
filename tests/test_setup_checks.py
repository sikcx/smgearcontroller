import unittest
from unittest.mock import patch

from app.setup_checks import collect_setup_checks


class SetupCheckTests(unittest.TestCase):
    def test_setup_checks_are_read_only_and_report_missing_controller(self):
        with patch("app.setup_checks._module_available", side_effect=lambda name: name == "bleak"), \
             patch("app.setup_checks.shutil.which", side_effect=lambda name: "/usr/bin/bluetoothctl" if name == "bluetoothctl" else None), \
             patch("app.setup_checks.Path.exists", return_value=True), \
             patch.dict("os.environ", {"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0"}, clear=True):
            checks = collect_setup_checks({"state": "disconnected"})
        self.assertTrue(checks["bleak"]["ok"])
        self.assertFalse(checks["evdev"]["ok"])
        self.assertTrue(checks["bluez"]["ok"])
        self.assertTrue(checks["session"]["ok"])
        self.assertFalse(checks["daemon"]["ok"])
        self.assertIn("disconnected", checks["daemon"]["detail"])

    def test_setup_check_handles_unknown_session_and_missing_daemon_data(self):
        with patch("app.setup_checks._module_available", return_value=False), \
             patch("app.setup_checks.shutil.which", return_value=None), \
             patch("app.setup_checks.Path.exists", return_value=False), \
             patch.dict("os.environ", {}, clear=True):
            checks = collect_setup_checks()
        self.assertFalse(checks["bluez"]["ok"])
        self.assertFalse(checks["session"]["ok"])
        self.assertFalse(checks["daemon"]["ok"])
        self.assertIn("no data", checks["daemon"]["detail"])


if __name__ == "__main__":
    unittest.main()
