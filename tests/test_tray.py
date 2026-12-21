import os
import shutil
import subprocess
import unittest
from pathlib import Path


class TrayIntegrationTests(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("GEARVR_TEST_DBUS") == "1", "requires a private D-Bus session")
    def test_status_notifier_registration_and_activation(self):
        root = Path(__file__).resolve().parents[1]
        self.assertIsNotNone(shutil.which("dbus-run-session"))
        subprocess.run(["dbus-run-session", "--", "/usr/bin/python3", "-m", "tests.tray_session_probe"],
                       cwd=root, check=True, timeout=10)
