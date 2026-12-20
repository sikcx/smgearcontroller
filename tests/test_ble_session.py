import struct
import unittest
from app.ble_session import BleSession
from app.protocol import PACKET_SIZE


class BleSessionSnapshotTests(unittest.TestCase):
    def test_initial_state_is_disconnected_and_sends_no_writes(self):
        state = BleSession().snapshot()
        self.assertEqual(state["state"], "disconnected")
        self.assertEqual(state["packet_count"], 0)
        self.assertEqual(state["writes_sent"], 0)
        self.assertFalse(state["stream_start_command_sent"])
        self.assertIsNone(state["telemetry"])

    def test_notification_callback_updates_packet_snapshot(self):
        session = BleSession()
        packet = bytearray(PACKET_SIZE)
        for offset, timestamp in zip((0, 16, 32), (10, 20, 30)):
            struct.pack_into("<I6h", packet, offset, timestamp, 1, 2, 3, 4, 5, 6)
        packet[59] = 76
        session._on_notification(1, packet)
        state = session.snapshot()
        self.assertEqual(state["packet_count"], 1)
        self.assertEqual(state["telemetry"]["battery_percent"], 76)
        self.assertIsNotNone(state["last_packet_at"])


if __name__ == "__main__":
    unittest.main()
