"""Opt-in display integration test: GEARVR_TEST_GTK=1 python -m unittest ..."""
import os
import unittest
from unittest.mock import Mock, patch


@unittest.skipUnless(os.environ.get("GEARVR_TEST_GTK") == "1", "requires a GTK display")
class GtkDesktopTests(unittest.TestCase):
    def test_close_and_reopen_do_not_control_daemon(self):
        from app import desktop
        from app.daemon_control import DaemonControl
        from gi.repository import GLib

        clients = []
        def make_client(*args):
            client = Mock()
            clients.append(client)
            return client

        with patch.object(desktop, "DesktopClient", side_effect=make_client), \
             patch.object(desktop, "TrayItem"), \
             patch.object(DaemonControl, "start") as start, \
             patch.object(DaemonControl, "stop") as stop:
            app = desktop.ControlApplication()
            self.assertTrue(app.register(None))
            app.activate()
            context = GLib.MainContext.default()
            while context.pending():
                context.iteration(False)
            first = app.window
            self.assertIsNotNone(first)
            first.tabs.search.set_text("deadzone")
            first.tabs.filter(first.tabs.search)
            self.assertEqual(first.tabs.entries[first.tabs.get_current_page()][1], "Sensitivity")
            first.tabs.search.set_text("no-such-setting")
            first.tabs.filter(first.tabs.search)
            self.assertEqual(first.tabs.get_current_page(), -1)
            first.tabs.search.set_text("")
            first.tabs.filter(first.tabs.search)
            self.assertGreaterEqual(first.tabs.get_current_page(), 0)
            from daemon.vrcontroller.input_diagnostics import InputDiagnostics
            from daemon.vrcontroller.protocol import decode
            diagnostics = InputDiagnostics()
            diagnostics.feed(decode(bytes(60)))
            first.pending_frame = {"state": "connected", "diagnostics": diagnostics.snapshot()}
            first.render_frame()
            first.tabs.set_current_page(first.test_page)
            first.start_test(None)
            self.assertIsNotNone(first.live_test)
            first.self_test(None)
            self.assertIn("PASS", first.offline_results.get_text())
            first.show_error("test disconnect")
            self.assertTrue(first.live_test.interrupted)
            with patch.object(desktop, "save_air") as save_air, \
                 patch.object(desktop.input_config, "update_settings") as save_input:
                first.save_air(None)
                first.save_input(None)
                self.assertIn("sensitivity", save_air.call_args.args[0])
                self.assertIn("buttons", save_input.call_args.args[1])
            first.close()
            while context.pending():
                context.iteration(False)
            clients[0].close.assert_called_once()
            app.do_activate()
            self.assertIsNot(app.window, first)
            app.window.close()
            clients[1].close.assert_called_once()
            start.assert_not_called()
            stop.assert_not_called()
            app.do_shutdown()
