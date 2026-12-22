import unittest

from app.controller_insights import assess_controller_health, build_controller_report


class ControllerInsightsTests(unittest.TestCase):
    def test_report_contains_thirty_bounded_read_only_metrics(self):
        frame = {"state": "connected", "rate": 60, "battery": 88,
                 "stream_age_seconds": 0.2, "touch": [1023, 0],
                 "buttons": ["trigger"], "imu": [{"gyro": [1, 2, 3],
                 "accel": [0, 0, 16384]}]}
        samples = [{"timestamp": 10.0 + i * .02, "touch": [i, i],
                    "gyro": [i, i + 1, i + 2], "accel": [0, 0, 16384]}
                   for i in range(20)]
        report = build_controller_report(frame, samples, now=100)
        self.assertEqual(len(report), 30)
        self.assertEqual(report["connection_state"], "connected")
        self.assertEqual(report["battery_status"], "normal")
        self.assertEqual(report["pressed_buttons"], ["trigger"])
        self.assertEqual(report["touchpad_sample_count"], 20)
        self.assertTrue(report["gyro_vector_valid"])

    def test_invalid_or_missing_telemetry_is_reported_not_raised(self):
        report = build_controller_report({"battery": float("nan"),
                                          "touch": [float("inf"), -1],
                                          "imu": [{"gyro": [1, float("nan"), 2]}]})
        self.assertEqual(len(report), 30)
        self.assertIsNone(report["battery_percent"])
        self.assertFalse(report["touch_active"])
        self.assertFalse(report["gyro_vector_valid"])
        self.assertEqual(report["input_telemetry_completeness_percent"], 0)

    def test_calibration_age_and_quality_are_summarised(self):
        calibration = {
            "updated": 1000,
            "gyroscope_offset": {"x": 0, "y": 0, "z": 0},
            "accelerometer_offset": {"x": 0, "y": 0, "z": 0},
            "stationary_quality": {
                "gyroscope_raw": {axis: {"p90_deviation": 2} for axis in "xyz"},
                "accelerometer_raw": {axis: {"p90_deviation": 5} for axis in "xyz"},
            },
        }
        report = build_controller_report({}, calibration=calibration, now=1000 + 86400 * 4)
        self.assertEqual(report["calibration_age_days"], 4)
        self.assertEqual(report["calibration_gyro_p90_max_raw"], 2)
        self.assertEqual(report["calibration_accel_p90_max_raw"], 5)


if __name__ == "__main__":
    unittest.main()
