import asyncio
import struct
import sys
import types
import unittest
from unittest.mock import patch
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


    def test_concurrent_loop_requests_share_one_event_loop(self):
        import threading

        session = BleSession()
        loops = []
        errors = []

        def get_loop():
            try:
                loops.append(session._ensure_loop())
            except Exception as exc:
                errors.append(exc)

        workers = [threading.Thread(target=get_loop) for _ in range(12)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()

        self.assertEqual(errors, [])
        self.assertEqual(len(loops), 12)
        self.assertTrue(all(loop is loops[0] for loop in loops))

    def test_disconnect_attempts_link_close_when_stop_notify_fails(self):
        class FakeClient:
            is_connected = True

            def __init__(self):
                self.disconnected = False

            async def stop_notify(self, _uuid):
                raise RuntimeError("notifications already stopped")

            async def disconnect(self):
                self.disconnected = True
                self.is_connected = False

        session = BleSession()
        client = FakeClient()
        session._client = client
        session._address = "AA:BB:CC:DD:EE:FF"
        asyncio.run(session._disconnect())

        self.assertTrue(client.disconnected)
        self.assertEqual(session.snapshot()["state"], "disconnected")
        self.assertIsNone(session.snapshot()["address"])

    def test_disconnect_during_notify_setup_is_not_reported_connected(self):
        class FakeClient:
            def __init__(self, _address, disconnected_callback=None):
                self.is_connected = False
                self.callback = disconnected_callback

            async def connect(self):
                self.is_connected = True

            async def start_notify(self, _uuid, _callback):
                self.is_connected = False
                self.callback(self)

            async def disconnect(self):
                self.is_connected = False

        fake_bleak = types.SimpleNamespace(BleakClient=FakeClient)
        session = BleSession()
        with patch.dict(sys.modules, {"bleak": fake_bleak}):
            with self.assertRaisesRegex(RuntimeError, "disconnected during notification setup"):
                asyncio.run(session._connect("AA:BB:CC:DD:EE:FF"))

        self.assertEqual(session.snapshot()["state"], "error")
        self.assertIsNone(session.snapshot()["address"])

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
