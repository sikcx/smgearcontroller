import unittest

from app.air_config import AIR_DEFAULTS, validate_air


class AirConfigTests(unittest.TestCase):
    def test_motion_clutch_defaults_to_disabled(self):
        self.assertEqual(AIR_DEFAULTS["clutch_button"], "none")
        self.assertEqual(validate_air(dict(AIR_DEFAULTS))["clutch_button"], "none")

    def test_motion_clutch_accepts_physical_controller_buttons(self):
        for button in ("none", "trigger", "click", "home", "back", "vol_up", "vol_down"):
            with self.subTest(button=button):
                self.assertEqual(validate_air({"clutch_button": button})["clutch_button"], button)

    def test_motion_clutch_rejects_unknown_or_non_string_values(self):
        for button in ("shell", "", None, True):
            with self.subTest(button=button), self.assertRaises(ValueError):
                validate_air({"clutch_button": button})


if __name__ == "__main__":
    unittest.main()
