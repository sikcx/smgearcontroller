import concurrent.futures
import tempfile
import unittest
from pathlib import Path

from app.input_config import ConfigError, read_settings, update_settings, validate_text


class InputConfigTests(unittest.TestCase):
    def test_concurrent_updates_preserve_both_sections(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                first = pool.submit(update_settings, path, {"pointer": {"speed": 2.0}})
                second = pool.submit(update_settings, path, {"buttons": {"trigger": "none"}})
                first.result(timeout=5)
                second.result(timeout=5)
            settings = read_settings(path)
            self.assertEqual(settings["pointer"]["speed"], 2.0)
            self.assertEqual(settings["buttons"]["trigger"], "none")

    def test_defaults_and_persistent_update(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            self.assertTrue(read_settings(path)["features"]["touchpad"])
            update_settings(path, {"pointer": {"speed": 2.0, "invert_x": True},
                                   "buttons": {"trigger": "none"},
                                   "features": {"scroll": False}})
            saved = read_settings(path)
            self.assertEqual(saved["pointer"]["speed"], 2.0)
            self.assertTrue(saved["pointer"]["invert_x"])
            self.assertEqual(saved["buttons"]["trigger"], "none")
            self.assertFalse(saved["features"]["scroll"])

    def test_preserves_other_settings_and_comments(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text('[device]\nauto_pair = false\n\n[pointer]\nspeed = 1.0 # keep comment\n')
            update_settings(path, {"pointer": {"speed": 1.5}, "scroll": {"natural": True}})
            text = path.read_text()
            self.assertIn("auto_pair = false", text)
            self.assertIn("# keep comment", text)
            self.assertTrue(read_settings(path)["scroll"]["natural"])

    def test_invalid_updates_leave_file_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            original = "[pointer]\nspeed = 1.0\n"
            path.write_text(original)
            for changes in ({"pointer": {"speed": -1}}, {"pointer": {"speed": float("nan")}},
                            {"pointer": {"acceleration": 4}}, {"buttons": {"trigger": "KEY_INVALID"}},
                            {"features": {"touchpad": "false"}}, {"unknown": {}}):
                with self.subTest(changes=changes), self.assertRaises((ConfigError, ValueError)):
                    update_settings(path, changes)
                self.assertEqual(path.read_text(), original)

    def test_raw_editor_validation(self):
        validate_text("[pointer]\nspeed = 2.0\n")
        with self.assertRaises(ValueError):
            validate_text("[pointer]\nspeed = nan\n")
