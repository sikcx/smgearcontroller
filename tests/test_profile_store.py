import json
import tempfile
import unittest
from pathlib import Path

from app.profile_store import load_profiles, save_profile


class ProfileStoreTests(unittest.TestCase):
    def test_legacy_air_mouse_profile_gets_new_safe_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            path.write_text(json.dumps({"Old desk": {"sensitivity": 1.5}}))
            profile = load_profiles(path)["Old desk"]
            self.assertEqual(profile["sensitivity"], 1.5)
            self.assertEqual(profile["clutch_button"], "none")
            self.assertFalse(profile["enabled"])

    def test_saved_profile_preserves_motion_clutch_choice(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "profiles.json"
            profiles = save_profile("Desk", {
                "sensitivity": 1.2, "clutch_button": "home",
            }, path)
            self.assertEqual(profiles["Desk"]["clutch_button"], "home")
            self.assertEqual(load_profiles(path)["Desk"]["clutch_button"], "home")


if __name__ == "__main__":
    unittest.main()
