import csv
import io
import json
import math
import unittest

from app.session_report import render_session_csv, render_session_json


class SessionReportTests(unittest.TestCase):
    def setUp(self):
        self.samples = [{
            "timestamp": 123.5,
            "state": "connected",
            "rate": 68,
            "buttons": ["trigger", "home"],
            "touch": [120, 450],
            "gyro": [1.5, -2, 3],
            "accel": [10, 20, 30],
            "address": "AA:BB:CC:DD:EE:FF",
        }]

    def test_json_export_contains_summary_and_excludes_device_address(self):
        report = json.loads(render_session_json(
            self.samples, started_at=100, observed_updates=605,
            button_counts={"trigger": 2}))
        self.assertEqual(report["format"], "gvr-control-deck-session-v1")
        self.assertEqual(report["captured_samples"], 1)
        self.assertEqual(report["dropped_older_samples"], 604)
        self.assertEqual(report["button_presses"], {"trigger": 2})
        self.assertEqual(report["samples"][0]["gyro"], [1.5, -2, 3])
        self.assertNotIn("AA:BB:CC:DD:EE:FF", json.dumps(report))

    def test_non_finite_sensor_values_are_exported_as_null(self):
        sample = dict(self.samples[0], gyro=[float("nan"), float("inf"), 1])
        report = json.loads(render_session_json([sample]))
        self.assertEqual(report["samples"][0]["gyro"], [None, None, 1])

    def test_csv_export_has_flat_sensor_columns(self):
        rows = list(csv.DictReader(io.StringIO(render_session_csv(self.samples))))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["touch_x"], "120")
        self.assertEqual(rows[0]["gyro_z"], "3")
        self.assertEqual(rows[0]["buttons"], "trigger|home")

    def test_missing_sensor_values_remain_blank_in_csv(self):
        rows = list(csv.DictReader(io.StringIO(render_session_csv([{"state": "idle"}]))))
        self.assertEqual(rows[0]["gyro_x"], "")
        self.assertEqual(rows[0]["touch_y"], "")


if __name__ == "__main__":
    unittest.main()
