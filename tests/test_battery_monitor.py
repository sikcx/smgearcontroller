import unittest

from app.battery_monitor import BatteryHistory


class BatteryHistoryTests(unittest.TestCase):
    def test_empty_report_is_unknown(self):
        report = BatteryHistory().report()
        self.assertIsNone(report["current"])
        self.assertIsNone(report["rate_percent_per_hour"])

    def test_tracks_only_changed_valid_levels(self):
        history = BatteryHistory()
        self.assertTrue(history.add(90, now=1))
        self.assertTrue(history.add(90, now=2))
        self.assertTrue(history.add(89, now=3))
        self.assertEqual(history.report()["samples"], 2)
        self.assertEqual(history.report()["change_percent"], -1)

    def test_estimates_drain_only_after_minimum_span(self):
        history = BatteryHistory(minimum_span_seconds=300)
        history.add(80, now=10)
        history.add(75, now=310)
        self.assertEqual(history.report()["rate_percent_per_hour"], -60.0)

    def test_does_not_estimate_from_short_or_flat_history(self):
        history = BatteryHistory()
        history.add(80, now=1)
        history.add(79, now=120)
        self.assertIsNone(history.report()["rate_percent_per_hour"])

    def test_rejects_invalid_levels_and_non_monotonic_time(self):
        history = BatteryHistory()
        for value in (True, -1, 101, float("nan"), "50", None):
            self.assertFalse(history.add(value, now=1))
        self.assertTrue(history.add(50, now=2))
        self.assertFalse(history.add(49, now=2))
        self.assertEqual(history.report()["current"], 50)

    def test_history_is_bounded(self):
        history = BatteryHistory(window=3, minimum_span_seconds=1)
        for index, level in enumerate((100, 99, 98, 97, 96)):
            history.add(level, now=index * 100)
        report = history.report()
        self.assertEqual(report["samples"], 3)
        self.assertEqual(report["current"], 96)
        self.assertEqual(report["minimum"], 96)
        self.assertEqual(report["maximum"], 98)

    def test_reset_clears_history(self):
        history = BatteryHistory()
        history.add(80, now=1)
        history.reset()
        self.assertEqual(history.report()["samples"], 0)


if __name__ == "__main__":
    unittest.main()
