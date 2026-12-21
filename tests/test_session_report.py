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
        self.assertEqual(report["summary"]["sensors_raw_counts"]["gyro"]["x"]["mean"], 1.5)
        self.assertEqual(report["summary"]["sample_interval_ms"]["count"], 0)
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

    def test_summary_calculates_intervals_and_axis_statistics(self):
        from app.session_report import summarize_samples
        samples = [
            {"timestamp": 10.0, "gyro": [1, 2, 3], "accel": [4, 5, 6]},
            {"timestamp": 10.02, "gyro": [3, 4, 5], "accel": [6, 7, 8]},
            {"timestamp": 10.07, "gyro": [5, 6, 7], "accel": [8, 9, 10]},
        ]
        summary = summarize_samples(samples)
        self.assertEqual(summary["sample_interval_ms"]["count"], 2)
        self.assertAlmostEqual(summary["sample_interval_ms"]["mean"], 35)
        self.assertEqual(summary["sample_interval_ms"]["max"], 50)
        self.assertEqual(summary["sampled_duration_seconds"], 0.07)
        self.assertEqual(summary["sensors_raw_counts"]["gyro"]["x"]["min"], 1)
        self.assertEqual(summary["sensors_raw_counts"]["gyro"]["x"]["max"], 5)
        self.assertEqual(summary["sensors_raw_counts"]["gyro"]["x"]["mean"], 3)

    def test_summary_records_observed_button_edges(self):
        from app.session_report import summarize_samples
        summary = summarize_samples([
            {"timestamp": 1.0, "buttons": []},
            {"timestamp": 1.1, "buttons": ["trigger"]},
            {"timestamp": 1.2, "buttons": ["trigger", "home"]},
            {"timestamp": 1.3, "buttons": ["home"]},
            {"timestamp": 1.4, "buttons": []},
        ])
        events = summary["observed_button_events"]
        self.assertEqual(
            [(event["button"], event["event"]) for event in events],
            [("trigger", "pressed"), ("home", "pressed"),
             ("trigger", "released"), ("home", "released")])

    def test_summary_handles_empty_or_invalid_timestamps(self):
        from app.session_report import summarize_samples
        summary = summarize_samples([
            {"timestamp": float("nan"), "gyro": [None, None, None]},
            {"timestamp": "invalid"},
        ])
        self.assertEqual(summary["sample_interval_ms"]["count"], 0)
        self.assertIsNone(summary["sample_interval_ms"]["mean"])
        self.assertEqual(summary["sensors_raw_counts"]["gyro"]["x"]["samples"], 0)

    def test_missing_sensor_values_remain_blank_in_csv(self):
        rows = list(csv.DictReader(io.StringIO(render_session_csv([{"state": "idle"}]))))
        self.assertEqual(rows[0]["gyro_x"], "")
        self.assertEqual(rows[0]["touch_y"], "")

    def test_summary_reports_retained_sample_data_quality(self):
        from app.session_report import summarize_samples
        summary = summarize_samples([
            {"timestamp": 2.0, "gyro": [1, 2, 3]},
            {"timestamp": 2.0, "gyro": [1, 2, 3]},
            {"timestamp": 1.5, "gyro": [1, 2, 3]},
            {"timestamp": 3.0, "gyro": [1, 2, 3]},
            {"timestamp": float("nan")},
        ])
        quality = summary["data_quality"]
        self.assertEqual(quality["samples_total"], 5)
        self.assertEqual(quality["timestamps_valid"], 4)
        self.assertEqual(quality["timestamps_invalid"], 1)
        self.assertEqual(quality["out_of_order_timestamp_steps"], 1)
        self.assertEqual(quality["duplicate_timestamp_steps"], 1)
        self.assertEqual(quality["desktop_update_pauses_over_1s"], 0)

    def test_summary_flags_long_desktop_update_pause_without_calling_it_packet_loss(self):
        from app.session_report import summarize_samples
        quality = summarize_samples([
            {"timestamp": 1.0}, {"timestamp": 2.5}
        ])["data_quality"]
        self.assertEqual(quality["desktop_update_pauses_over_1s"], 1)
        self.assertEqual(quality["longest_desktop_update_pause_ms"], 1500)
        self.assertIn("not proof of BLE packet loss", quality["note"])


if __name__ == "__main__":
    unittest.main()
