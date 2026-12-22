import math
import unittest

from app.touchpad_diagnostics import TouchpadRangeTracker


class TouchpadRangeTrackerTests(unittest.TestCase):
    def test_tracks_observed_coordinate_ranges_and_coverage(self):
        tracker = TouchpadRangeTracker()
        self.assertTrue(tracker.add((100, 200)))
        self.assertTrue(tracker.add((900, 800)))
        self.assertTrue(tracker.add((500, 450)))
        report = tracker.snapshot()
        self.assertEqual(report["count"], 3)
        self.assertEqual(report["x"]["minimum"], 100)
        self.assertEqual(report["x"]["maximum"], 900)
        self.assertAlmostEqual(report["x"]["coverage_percent"], 800 / 1023 * 100)
        self.assertEqual(report["y"]["minimum"], 200)
        self.assertEqual(report["y"]["maximum"], 800)

    def test_ignores_invalid_or_out_of_range_coordinates(self):
        tracker = TouchpadRangeTracker()
        for point in (None, (1,), ("bad", 2), (float("nan"), 3),
                      (1024, 1), (-1, 0), (0, float("inf"))):
            self.assertFalse(tracker.add(point))
        self.assertEqual(tracker.snapshot(), {"count": 0, "x": None, "y": None})

    def test_reset_clears_observed_range(self):
        tracker = TouchpadRangeTracker()
        tracker.add((0, 1023))
        tracker.reset()
        self.assertEqual(tracker.snapshot(), {"count": 0, "x": None, "y": None})


if __name__ == "__main__":
    unittest.main()
