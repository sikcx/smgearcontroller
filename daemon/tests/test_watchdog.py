import unittest

from vrcontroller.daemon import stream_stalled


class StreamWatchdogTests(unittest.TestCase):
    def test_waits_for_first_packet_then_times_out(self):
        self.assertFalse(stream_stalled(None, 10.0, 17.9))
        self.assertTrue(stream_stalled(None, 10.0, 18.1))

    def test_detects_stalled_stream_and_accepts_fresh_packet(self):
        self.assertFalse(stream_stalled(20.0, 0.0, 24.9))
        self.assertTrue(stream_stalled(20.0, 0.0, 25.1))


if __name__ == "__main__":
    unittest.main()
