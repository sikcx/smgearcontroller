import unittest

from app.connection_history import ConnectionHistory


class ConnectionHistoryTests(unittest.TestCase):
    def test_tracks_connected_uptime(self):
        history = ConnectionHistory()
        history.update("connected", now=10)
        self.assertEqual(history.snapshot(now=17)["uptime_seconds"], 7.0)
        self.assertEqual(history.snapshot(now=17)["disconnects"], 0)

    def test_counts_only_observed_connected_to_disconnected_edges(self):
        history = ConnectionHistory()
        history.update("disconnected", now=1)
        history.update("connected", now=2)
        history.update("connected", now=3)
        history.update("disconnected", now=4)
        history.update("disconnected", now=5)
        self.assertEqual(history.snapshot(now=5)["disconnects"], 1)

    def test_stream_error_ends_connected_period(self):
        history = ConnectionHistory()
        history.update("connected", now=10)
        result = history.stream_error("socket closed", now=12)
        self.assertFalse(result["connected"])
        self.assertEqual(result["disconnects"], 1)
        self.assertEqual(result["last_reason"], "socket closed")

    def test_reset_clears_disconnect_count_and_preserves_connection(self):
        history = ConnectionHistory()
        history.update("connected", now=2)
        history.update("disconnected", now=3)
        history.update("connected", now=4)
        result = history.reset(now=5)
        self.assertEqual(result["disconnects"], 0)
        self.assertTrue(result["connected"])
        self.assertEqual(result["uptime_seconds"], 0.0)

    def test_stream_error_while_already_disconnected_does_not_count_drop(self):
        history = ConnectionHistory()
        result = history.stream_error("offline", now=2)
        self.assertEqual(result["disconnects"], 0)


if __name__ == "__main__":
    unittest.main()
