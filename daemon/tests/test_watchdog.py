import unittest

from vrcontroller.daemon import FIRST_PACKET_TIMEOUT, PACKET_STALE_TIMEOUT


def stream_is_stale(started_at, last_packet_at, now):
    if last_packet_at is None:
        return now - started_at > FIRST_PACKET_TIMEOUT
    return now - last_packet_at > PACKET_STALE_TIMEOUT


class StreamWatchdogTests(unittest.TestCase):
    def test_waits_for_first_packet_then_times_out(self):
        self.assertFalse(stream_is_stale(10.0, None, 17.9))
        self.assertTrue(stream_is_stale(10.0, None, 18.1))

    def test_detects_stalled_stream_and_accepts_fresh_packet(self):
        self.assertFalse(stream_is_stale(0.0, 20.0, 24.9))
        self.assertTrue(stream_is_stale(0.0, 20.0, 25.1))


if __name__ == "__main__":
    unittest.main()
