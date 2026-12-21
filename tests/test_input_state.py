import math
import unittest

from app.input_state import keyboard_should_remain_suspended
from app.validation import finite_median


class InputSafetyTests(unittest.TestCase):
    def test_keyboard_emergency_lock_persists_while_any_button_is_held(self):
        self.assertTrue(keyboard_should_remain_suspended(True, {"trigger"}))
        self.assertFalse(keyboard_should_remain_suspended(True, set()))
        self.assertFalse(keyboard_should_remain_suspended(False, {"trigger"}))

    def test_calibration_median_accepts_finite_values(self):
        self.assertEqual(finite_median([1, 9, 3, 5]), 4)
        self.assertEqual(finite_median([-2, 2, 0]), 0)

    def test_calibration_median_rejects_non_finite_values(self):
        for value in (math.nan, math.inf, -math.inf):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    finite_median([1, value, 3])

    def test_calibration_median_rejects_empty_samples(self):
        with self.assertRaises(ValueError):
            finite_median([])


if __name__ == "__main__":
    unittest.main()
