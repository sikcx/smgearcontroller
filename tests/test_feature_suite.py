import unittest

from app.feature_suite import (BACKUP_FORMAT, VirtualGamepad, integration_report, load_feature_state, save_feature_state,
    make_backup, validate_app_profiles, validate_backup, validate_gamepad_config,
    validate_gesture_actions, touchpad_to_stick)


class FeatureSuiteTests(unittest.TestCase):
    def test_gesture_actions_allow_only_known_actions(self):
        self.assertEqual(validate_gesture_actions({"tap": "mouse-left-click"}),
                         {"tap": "mouse-left-click"})
        for value in ({"tap": "run-shell-command"}, {"unknown": "none"}, ["tap"]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_gesture_actions(value)

    def test_app_profiles_are_bounded_and_validated(self):
        profiles = {"steam": {"label": "Steam", "air_mouse": {},
                              "gesture_actions": {"tap": "none"},
                              "gamepad": {"sensitivity": 1.8,
                                          "button_map": {"trigger": "west"}}}}
        validated = validate_app_profiles(profiles)["steam"]
        self.assertEqual(validated["label"], "Steam")
        self.assertEqual(validated["gamepad"]["sensitivity"], 1.8)
        self.assertEqual(validated["gamepad"]["button_map"]["trigger"], "west")
        with self.assertRaises(ValueError):
            validate_app_profiles({"": {}})
        with self.assertRaises(ValueError):
            validate_app_profiles({"steam": {"label": "x", "unknown": True}})

    def test_gamepad_is_disabled_by_default_and_requires_mode(self):
        self.assertEqual(validate_gamepad_config({})["enabled"], False)
        with self.assertRaises(ValueError):
            validate_gamepad_config({"enabled": True})
        self.assertTrue(validate_gamepad_config(
            {"enabled": True, "mode": "touchpad"})["enabled"])
        default_map = validate_gamepad_config({})["button_map"]
        self.assertEqual(default_map["trigger"], "south")
        self.assertEqual(default_map["click"], "east")
        custom = validate_gamepad_config({
            "button_map": {"trigger": "north", "click": "none"}})["button_map"]
        self.assertEqual(custom["trigger"], "north")
        self.assertIsNone(custom["click"])
        self.assertEqual(custom["home"], "start")
        for value in ({"mode": "shell"}, {"deadzone": 2},
                      {"sensitivity": float("nan")}, {"response_curve": 3.0},
                      {"invert_x": "yes"},
                      {"button_map": {"trigger": "shell"}},
                      {"button_map": {"unknown": "south"}}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_gamepad_config(value)

    def test_touchpad_to_stick_deadzone_sensitivity_and_bounds(self):
        self.assertEqual(touchpad_to_stick([511.5, 511.5]), (0, 0))
        self.assertEqual(touchpad_to_stick([520, 520], deadzone=0.12), (0, 0))
        self.assertEqual(touchpad_to_stick(None), (0, 0))
        self.assertEqual(touchpad_to_stick([1023, 511.5]), (32767, 0))
        self.assertEqual(touchpad_to_stick([0, 1023]), (-23170, 23170))
        self.assertEqual(touchpad_to_stick([1023, 511.5], invert_x=True), (-32767, 0))
        self.assertEqual(touchpad_to_stick([767.25, 511.5], deadzone=0,
                                           response_curve=2.0), (8192, 0))
        with self.assertRaises(ValueError):
            touchpad_to_stick([float("nan"), 0])
        with self.assertRaises(ValueError):
            touchpad_to_stick([0, 0], sensitivity=5)

    def test_virtual_gamepad_does_not_open_on_construction(self):
        gamepad = VirtualGamepad()
        self.assertFalse(gamepad.enabled)
        with self.assertRaises(RuntimeError):
            gamepad.write_button("south", True)
        self.assertEqual(gamepad.disable(), {"enabled": False})

    def test_backup_round_trip_shape_and_validation(self):
        payload = make_backup({}, {}, {}, gesture_actions={"tap": "none"},
                              app_profiles={"steam": {"label": "Steam"}},
                              gamepad={"enabled": False})
        self.assertEqual(payload["format"], BACKUP_FORMAT)
        self.assertIs(validate_backup(payload), payload)
        payload["gesture_actions"] = {"tap": "arbitrary"}
        with self.assertRaises(ValueError):
            validate_backup(payload)

    def test_integration_report_is_non_destructive(self):
        report = integration_report()
        self.assertEqual(set(report), {
            "steam", "steamcmd", "sdl2", "sdl3", "session", "display",
            "steam_runtime", "sdl2_library", "sdl3_library", "uinput_writable",
        })

    def test_feature_state_round_trip(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "feature-state.json"
            saved = save_feature_state(path, {
                "gesture_actions": {"tap": "mouse-left-click"},
                "app_profiles": {"steam": {"label": "Steam", "air_mouse": {"sensitivity": 1.5}}},
                "gamepad": {"enabled": False}})
            self.assertEqual(load_feature_state(path), saved)



if __name__ == "__main__":
    unittest.main()
