import ast
from html.parser import HTMLParser
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PageParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.pages = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if "id" in attrs:
            self.ids.add(attrs["id"])
        if tag == "section" and "page" in attrs.get("class", "").split():
            self.pages.add(attrs.get("id"))


class ProjectSmokeTests(unittest.TestCase):
    def test_backend_compiles(self):
        source = (ROOT / "app" / "server.py").read_text(encoding="utf-8")
        compile(source, "app/server.py", "exec")

    def test_dashboard_contains_core_pages(self):
        parser = PageParser()
        parser.feed((ROOT / "web" / "index.html").read_text(encoding="utf-8"))
        for page in (
            "page-overview", "page-bluetooth", "page-sensors",
            "page-mapping", "page-calibration", "page-airmouse",
            "page-gamepad", "page-profiles", "page-config", "page-logs", "page-diagnostics", "page-recorder",
        ):
            self.assertIn(page, parser.pages)

    def test_new_feature_apis_are_present(self):
        source = (ROOT / "app" / "server.py").read_text(encoding="utf-8")
        self.assertIn("/api/calibration", source)
        self.assertIn("/api/diagnostics", source)
        self.assertIn("accelerometer_offset", source)
        self.assertIn("/api/history", source)
        self.assertIn("/api/export", source)
        self.assertIn("/api/import", source)
        self.assertIn("/api/upstream/telemetry", source)
        self.assertIn("/api/upstream/history", source)
        self.assertIn("http://127.0.0.1:8765/events", source)
        self.assertIn("Gear VR Gyro Air Mouse", source)
        self.assertIn("/api/airmouse/status", source)
        self.assertIn("_gyro_output_update(snap)", source)
        self.assertIn("_keyboard_output_update(snap)", source)
        self.assertIn("/api/keyboard/status", source)
        self.assertIn("/api/keyboard/release", source)
        self.assertIn("keyboard_suspended", source)
        self.assertIn("KEYBOARD_ALLOWED", source)
        self.assertIn("keyboard_last_tap", source)
        self.assertIn("allowed_behaviors", source)
        self.assertIn("keyboard_toggled_keys", source)
        self.assertIn("if keyboard_device is not None:", source)
        self.assertIn("Unknown controller button", source)

    def test_backend_is_localhost_only(self):
        source = (ROOT / "app" / "server.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        binds = [node.args[0] for node in ast.walk(tree)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                 and node.func.id == "ThreadingHTTPServer"]
        self.assertEqual(len(binds), 1)
        self.assertIsInstance(binds[0], ast.Tuple)
        self.assertEqual(ast.literal_eval(binds[0].elts[0]), "127.0.0.1")
        self.assertIn("os.environ.get('GEARVR_DASHBOARD_PORT','8766')", source)
        self.assertNotIn("Access-Control-Allow-Origin", source)

    def test_action_api_uses_fixed_allowlist(self):
        source = (ROOT / "app" / "server.py").read_text(encoding="utf-8")
        self.assertIn("if action not in cmds", source)
        self.assertIn("Request body too large", source)


if __name__ == "__main__":
    unittest.main()
