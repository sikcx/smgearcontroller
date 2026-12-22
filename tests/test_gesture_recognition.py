import unittest

from app.gesture_recognition import GestureRecognizer


class GestureRecognizerTests(unittest.TestCase):
    def test_tap(self):
        recognizer = GestureRecognizer()
        self.assertIsNone(recognizer.feed(1.0, 100, 100, True))
        self.assertEqual(recognizer.feed(1.12, 104, 103, True), None)
        self.assertEqual(recognizer.feed(1.18, 104, 103, False), "tap")

    def test_directional_swipes(self):
        cases = ((200, 100, "swipe-right"), (0, 100, "swipe-left"),
                 (100, 200, "swipe-down"), (100, 0, "swipe-up"))
        for x, y, expected in cases:
            with self.subTest(expected=expected):
                recognizer = GestureRecognizer()
                recognizer.feed(0, 100, 100, True)
                recognizer.feed(.1, x, y, True)
                self.assertEqual(recognizer.feed(.2, x, y, False), expected)

    def test_hold(self):
        recognizer = GestureRecognizer()
        recognizer.feed(0, 20, 20, True)
        self.assertIsNone(recognizer.feed(.8, 22, 20, True))
        self.assertEqual(recognizer.feed(.9, 22, 20, False), "hold")

    def test_movement_outside_tap_slop_is_not_a_tap(self):
        recognizer = GestureRecognizer()
        recognizer.feed(0, 0, 0, True)
        recognizer.feed(.1, 30, 0, True)
        self.assertIsNone(recognizer.feed(.15, 30, 0, False))

    def test_ignores_idle_release_and_resets_on_bad_sample(self):
        recognizer = GestureRecognizer()
        self.assertIsNone(recognizer.feed(0, 0, 0, False))
        recognizer.feed(1, 0, 0, True)
        recognizer.feed(1.1, float("nan"), 0, True)
        self.assertIsNone(recognizer.feed(1.2, 0, 0, False))

    def test_backwards_clock_reanchors_without_false_gesture(self):
        recognizer = GestureRecognizer()
        recognizer.feed(5, 0, 0, True)
        recognizer.feed(4, 0, 0, True)
        self.assertIsNone(recognizer.feed(4.1, 0, 0, False))

    def test_threshold_validation(self):
        with self.assertRaises(ValueError):
            GestureRecognizer(tap_seconds=1, hold_seconds=.5)
        with self.assertRaises(ValueError):
            GestureRecognizer(swipe_distance=10, tap_slop=20)


if __name__ == "__main__":
    unittest.main()
