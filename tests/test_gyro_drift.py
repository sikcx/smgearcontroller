import math
import unittest

from app.gyro_drift import GyroDriftMonitor


class GyroDriftMonitorTests(unittest.TestCase):
    def test_empty_and_collecting_states(self):
        monitor = GyroDriftMonitor()
        self.assertEqual(monitor.report()["quality"], "no data")
        monitor.add([1, 2, 3])
        self.assertEqual(monitor.report()["quality"], "collecting")

    def test_stationary_bias_and_noise(self):
        monitor = GyroDriftMonitor()
        for index in range(40):
            monitor.add([10 + index % 2, -4, 2])
        report = monitor.report()
        self.assertEqual(report["quality"], "steady")
        self.assertAlmostEqual(report["mean"][0], 10.5)
        self.assertGreater(report["sigma"][0], 0)
        self.assertEqual(report["samples"], 40)

    def test_motion_variation_is_reported_as_noisy(self):
        monitor = GyroDriftMonitor()
        for index in range(40):
            monitor.add([500 if index % 2 else -500, 0, 0])
        self.assertEqual(monitor.report()["quality"], "noisy")

    def test_window_is_bounded_and_resettable(self):
        monitor = GyroDriftMonitor(window=4)
        for index in range(10):
            monitor.add([index, 0, 0])
        self.assertEqual(monitor.report()["samples"], 4)
        self.assertAlmostEqual(monitor.report()["mean"][0], 7.5)
        monitor.reset()
        self.assertEqual(monitor.report()["samples"], 0)

    def test_rejects_invalid_values(self):
        monitor = GyroDriftMonitor()
        for value in ([1, 2], [1, float("nan"), 3], [1, float("inf"), 3],
                      [1, 2, 40000], "bad"):
            self.assertFalse(monitor.add(value))
        self.assertEqual(monitor.report()["samples"], 0)

    def test_window_validation(self):
        with self.assertRaises(ValueError):
            GyroDriftMonitor(window=1)


if __name__ == "__main__":
    unittest.main()
