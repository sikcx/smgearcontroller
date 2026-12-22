import json
import unittest
from types import SimpleNamespace

from app.feature_tests import BUTTONS, LiveTest, live_available, run_self_tests
from daemon.vrcontroller.input_diagnostics import InputDiagnostics
from daemon.vrcontroller.status import desktop_snapshot


def packet(buttons=(), touch=None, gyro=(0, 0, 0)):
    return SimpleNamespace(buttons=frozenset(buttons), touch=touch,
                           imu=[SimpleNamespace(gyro=gyro)] * 3)


def frame(diagnostics, touch=None):
    return {"state": "connected", "diagnostics": diagnostics.snapshot(), "touch": touch}


class FeatureTestTests(unittest.TestCase):
    def test_short_presses_count_even_between_ui_updates(self):
        d = InputDiagnostics()
        d.feed(packet())
        test = LiveTest(frame(d), now=0)
        for buttons in (("trigger",), ("trigger",), (), ("trigger",), ()):
            d.feed(packet(buttons))
        test.update(frame(d), now=1)
        self.assertEqual(test.results()["button_presses"]["trigger"], 2)
        self.assertEqual(test.results()["samples"], 15)

    def test_live_checks_and_report(self):
        d = InputDiagnostics()
        d.feed(packet(("home",)))
        test = LiveTest(frame(d), now=0)
        for i, button in enumerate(BUTTONS):
            d.feed(packet((button,), (i * 100, i * 50), (100 if i % 2 else -100, 0, 0)))
            d.feed(packet((), (i * 100 + 10, i * 50), (100 if i % 2 else -100, 0, 0)))
            test.update(frame(d, (i * 100, i * 50)), now=i + 1)
        report = test.report(now=7)
        self.assertTrue(all(report["checks"].values()))
        self.assertEqual(report["button_presses"]["home"], 1)
        self.assertGreater(report["gyro_sigma_raw"][0], 90)
        test.stop(now=8)
        self.assertEqual(test.report(now=99)["seconds"], 8)
        self.assertNotIn(d.session, json.dumps(test.report()))

    def test_disconnect_or_new_session_interrupts_test(self):
        for new_session in (False, True):
            with self.subTest(new_session=new_session):
                d = InputDiagnostics()
                d.feed(packet(touch=(0, 0)))
                test = LiveTest(frame(d), now=0)
                d.disconnect()
                d.feed(packet(("trigger",), touch=(100, 100)))
                if new_session:
                    d = InputDiagnostics()
                    d.feed(packet())
                test.update(frame(d), now=1)
                self.assertTrue(test.report()["interrupted"])
                self.assertEqual(test.ended, 1)
                self.assertEqual(test.results()["touch_moves"], 0)

    def test_disconnect_resets_touch_and_button_edges(self):
        d = InputDiagnostics()
        d.feed(packet(("trigger",), (0, 0)))
        d.disconnect()
        d.feed(packet(("trigger",), (100, 100)))
        self.assertEqual(d.buttons["trigger"], 2)
        self.assertEqual(d.touch_moves, 0)
        self.assertEqual(d.epoch, 1)

    def test_unavailable_and_invalid_diagnostics(self):
        d = InputDiagnostics()
        self.assertFalse(live_available(frame(d)))
        d.feed(packet())
        test = LiveTest(frame(d), now=0)
        invalid = frame(d)
        invalid["diagnostics"]["gyro_sum"] = [float("nan"), 0, 0]
        self.assertFalse(live_available(invalid))
        test.update(invalid, now=1)
        self.assertTrue(test.interrupted)
        with self.assertRaises(ValueError):
            LiveTest({"state": "connected"})

    def test_snapshot_and_offline_checks(self):
        d = InputDiagnostics()
        d.feed(packet())
        source = SimpleNamespace(input_diagnostics=d, snapshot=lambda: {
            "state": "connected", "packet": {"touch": (2, 3)},
            "events": [(float(i), "KEY_A", 1) for i in range(55)]})
        snapshot = desktop_snapshot(source)
        self.assertTrue(live_available(snapshot))
        self.assertEqual(snapshot["diagnostics"]["samples"], 3)
        self.assertEqual(len(snapshot["events"]), 40)
        self.assertEqual(snapshot["events"][0][0], 15.0)
        self.assertTrue(all(run_self_tests().values()))


if __name__ == "__main__":
    unittest.main()
