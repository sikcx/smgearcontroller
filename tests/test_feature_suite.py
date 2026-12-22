import unittest

from app.feature_suite import (BACKUP_FORMAT, VirtualGamepad, integration_report, load_feature_state, save_feature_state,
    make_backup, validate_app_profiles, validate_backup, validate_gamepad_config,
    validate_gesture_actions, gyro_to_stick)


class FeatureSuiteTests(unittest.TestCase):
    def test_gesture_actions_allow_only_known_actions(self):
        self.assertEqual(validate_gesture_actions({"tap": "mouse-left-click"}),
                         {"tap": "mouse-left-click"})
        for value in ({"tap": "run-shell-command"}, {"unknown": "none"}, ["tap"]):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_gesture_actions(value)

    def test_app_profiles_are_bounded_and_validated(self):
        profiles = {"steam": {"label": "Steam", "air_mouse": {},
                              "gesture_actions": {"tap": "none"}}}
        self.assertEqual(validate_app_profiles(profiles)["steam"]["label"], "Steam")
        with self.assertRaises(ValueError):
            validate_app_profiles({"": {}})
        with self.assertRaises(ValueError):
            validate_app_profiles({"steam": {"label": "x", "unknown": True}})

    def test_gamepad_is_disabled_by_default_and_requires_mode(self):
        self.assertEqual(validate_gamepad_config({})["enabled"], False)
        with self.assertRaises(ValueError):
            validate_gamepad_config({"enabled": True})
        self.assertTrue(validate_gamepad_config(
            {"enabled": True, "mode": "gyro"})["enabled"])
        for value in ({"mode": "shell"}, {"deadzone": 2}, {"sensitivity": float("nan")}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_gamepad_config(value)

    def test_gyro_camera_mapping_is_bounded_and_centres_noise(self):
        self.assertEqual(gyro_to_stick([0, 0, 0]), (0, 0))
        self.assertEqual(gyro_to_stick([20, 0, -20]), (0, 0))
        self.assertEqual(gyro_to_stick([900, 0, -900]), (-32767, 32767))
        self.assertEqual(gyro_to_stick([5000, 0, -5000]), (-32767, 32767))
        self.assertEqual(gyro_to_stick(None), (0, 0))
        with self.assertRaises(ValueError):
            gyro_to_stick([0, 0, 0], deadzone=100, full_scale=50)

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
