import unittest
from app.ble_session import BleSession


class BleSessionSnapshotTests(unittest.TestCase):
    def test_initial_state_is_disconnected_and_sends_no_writes(self):
        state = BleSession().snapshot()
        self.assertEqual(state["state"], "disconnected")
        self.assertEqual(state["packet_count"], 0)
        self.assertEqual(state["writes_sent"], 0)
        self.assertFalse(state["stream_start_command_sent"])
        self.assertIsNone(state["telemetry"])


if __name__ == "__main__":
    unittest.main()
