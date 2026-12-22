import asyncio
import json
import unittest
from collections import deque
from unittest.mock import Mock, patch

from app.gyro_motion import GyroMotion, stationary_quality
from app import server
from daemon.vrcontroller.daemon import Daemon
from daemon.vrcontroller.status import StatusServer


def sample(t, x=0, y=0, z=0):
    return {"t": t & 0xffffffff, "gyro": [x, y, z]}


def settings(**overrides):
    return dict({"smoothing": 0, "deadzone": 0, "sensitivity": 1,
                 "max_speed": 6000, "horizontal_axis": "z", "vertical_axis": "x"},
                **overrides)


def run_motion(samples, config=None, bias=None, batch=1):
    motion = GyroMotion()
    total = [0, 0]
    for i in range(0, len(samples), batch):
        dx, dy = motion.update(samples[i:i + batch], config or settings(), bias or {})
        total[0] += dx
        total[1] += dy
    return tuple(total)


class GyroMotionTests(unittest.TestCase):
    def test_all_samples_and_fractional_motion_are_batch_independent(self):
        samples = [sample(i * 4800, x=100, z=1000) for i in range(101)]
        single = run_motion(samples)
        self.assertEqual(single, run_motion(samples, batch=3))
        self.assertAlmostEqual(single[0], 720, delta=1)
        self.assertAlmostEqual(single[1], 72, delta=1)

    def test_bias_deadzone_and_stationary_noise(self):
        samples = [sample(i * 4800, x=21 + i % 3, z=-9 + i % 3) for i in range(1000)]
        self.assertEqual(run_motion(samples, settings(deadzone=3), {"x": 22, "z": -8}), (0, 0))

    def test_axis_gain_and_inversion(self):
        samples = [sample(i * 4800, x=100, y=200, z=300) for i in range(101)]
        normal = run_motion(samples)
        tuned = run_motion(samples, settings(horizontal_axis="y", vertical_axis="z",
                                             x_sensitivity=2, invert_x=True, invert_y=True))
        self.assertAlmostEqual(tuned[0], -normal[0] * 4 / 3, delta=2)
        self.assertAlmostEqual(tuned[1], -normal[1] * 3, delta=2)

    def test_smoothing_reduces_initial_response_and_converges(self):
        samples = [sample(i * 4800, z=1000) for i in range(101)]
        fast = run_motion(samples[:4])
        smooth = run_motion(samples[:4], settings(smoothing=.8))
        self.assertGreater(fast[0], smooth[0])
        self.assertGreater(smooth[0], 0)
        self.assertAlmostEqual(run_motion(samples, settings(smoothing=.8))[0],
                               run_motion(samples)[0], delta=30)
        self.assertEqual(run_motion(samples, settings(smoothing=.8)),
                         run_motion(samples, settings(smoothing=.8), batch=3))

    def test_wrap_duplicates_gaps_and_spikes_do_not_jump(self):
        motion = GyroMotion()
        self.assertEqual(motion.update([sample(0xfffffff0, z=1000)], settings(), {}), (0, 0))
        dx, _ = motion.update([sample(0xfffffff0, z=1000), sample(4784, z=1000)], settings(), {})
        self.assertGreater(dx, 0)
        self.assertEqual(motion.update([sample(100, z=1000)], settings(), {}), (0, 0))
        self.assertEqual(motion.update([sample(50000, z=1000), sample(54800, z=30000)], settings(), {}), (0, 0))
        self.assertGreater(motion.update([sample(59600, z=1000)], settings(), {})[0], 0)

    def test_reset_and_invalid_settings(self):
        motion = GyroMotion()
        motion.update([sample(0, z=1000), sample(4800, z=1000)], settings(), {})
        motion.reset()
        self.assertEqual(motion.update([sample(9600, z=1000)], settings(), {}), (0, 0))
        self.assertEqual(motion.update([sample(14400, z=1000)], settings(sensitivity=float("nan")), {}), (0, 0))
        self.assertIsNone(motion.timestamp)

    def test_controller_clock_restart_recovers_without_jump(self):
        motion = GyroMotion()
        motion.update([sample(1_000_000, z=1000)], settings(), {})
        self.assertEqual(motion.update([sample(0, z=1000), sample(4800, z=1000)], settings(), {}), (0, 0))
        self.assertGreater(motion.update([sample(9600, z=1000)], settings(), {})[0], 0)

    def test_stationary_calibration_rejects_motion_and_duplicate_timestamps(self):
        samples = [{"timestamp_raw": i, "gyroscope_raw": dict.fromkeys("xyz", 10),
                    "accelerometer_raw": {"x": 0, "y": 0, "z": 2048}} for i in range(20)]
        self.assertEqual(stationary_quality(samples)["gyroscope_raw"]["x"]["median"], 10)
        samples[0]["gyroscope_raw"]["x"] = 500
        samples[1]["gyroscope_raw"]["x"] = 500
        samples[2]["gyroscope_raw"]["x"] = 500
        with self.assertRaises(ValueError):
            stationary_quality(samples)
        samples[0]["timestamp_raw"] = 1
        with self.assertRaises(ValueError):
            stationary_quality(samples)


class GyroOutputTests(unittest.TestCase):
    def test_motion_clutch_pauses_pointer_and_reanchors_on_release(self):
        from evdev import ecodes
        mouse = Mock()
        mouse.device = None
        config = {"air_mouse": dict(settings(enabled=True), clutch_button="home",
                                    mouse_buttons={})}
        with patch.multiple(server, gyro_device=None, gyro_motion=GyroMotion(),
                            gyro_active_buttons=set(), gyro_previous_buttons=set()), \
             patch.object(server, "read_cached_json",
                          side_effect=lambda path, default: config if path == server.SETTINGS else {}), \
             patch("evdev.UInput", return_value=mouse):
            server._gyro_output_update({
                "packet": {"buttons": ["home"]},
                "imu_batch": [sample(0, z=1000), sample(4800, z=1000),
                              sample(9600, z=1000)]})
            self.assertFalse(any(call.args[:2] in (
                (ecodes.EV_REL, ecodes.REL_X), (ecodes.EV_REL, ecodes.REL_Y))
                for call in mouse.write.call_args_list))
            mouse.reset_mock()
            server._gyro_output_update({
                "packet": {"buttons": []},
                "imu_batch": [sample(14400, z=1000), sample(19200, z=1000)]})
            movement = [call.args[2] for call in mouse.write.call_args_list
                        if call.args[:2] == (ecodes.EV_REL, ecodes.REL_X)]
            self.assertEqual(len(movement), 1)
            self.assertLessEqual(abs(movement[0]), 8)
            server.release_virtual_inputs()

    def test_dashboard_consumes_batch_and_releases_on_disconnect(self):
        from evdev import ecodes
        mouse = Mock()
        mouse.device = None
        config = {"air_mouse": dict(settings(enabled=True), mouse_buttons={"trigger": "BTN_LEFT"})}
        with patch.multiple(server, gyro_device=None, gyro_motion=GyroMotion(),
                            gyro_active_buttons=set(), gyro_previous_buttons=set()), \
             patch.object(server, "read_cached_json", side_effect=lambda path, default: config if path == server.SETTINGS else {}), \
             patch("evdev.UInput", return_value=mouse):
            try:
                server._gyro_output_update({"packet": {"buttons": ["trigger"]}})
                server._gyro_output_update({"packet": {"buttons": ["trigger"]},
                                            "imu_batch": [sample(i * 4800, z=1000) for i in range(3)]})
                mouse.write.assert_any_call(ecodes.EV_KEY, ecodes.BTN_LEFT, 1)
                self.assertTrue(any(call.args[:2] == (ecodes.EV_REL, ecodes.REL_X)
                                    for call in mouse.write.call_args_list))
                server.release_virtual_inputs()
                mouse.write.assert_any_call(ecodes.EV_KEY, ecodes.BTN_LEFT, 0)
                self.assertIsNone(server.gyro_motion.timestamp)
                mouse.close.assert_called_once()
            finally:
                server.release_virtual_inputs()


class MotionStreamTests(unittest.IsolatedAsyncioTestCase):
    async def test_motion_stream_wakes_and_preserves_samples(self):
        daemon = Daemon.__new__(Daemon)
        daemon.motion_sequence = 1
        daemon.motion_packets = deque([(1, [sample(0), sample(4800), sample(9600)])], maxlen=16)
        daemon.telemetry_event = asyncio.Event()
        daemon.snapshot = lambda: {"state": "connected"}
        reader = asyncio.StreamReader()
        reader.feed_data(b"GET /events HTTP/1.1\r\n\r\n")
        reader.feed_eof()
        frames = []

        class Writer:
            def write(self, data):
                if data.startswith(b"data: "):
                    frames.append(json.loads(data[6:]))
            async def drain(self):
                if len(frames) == 1:
                    old = daemon.telemetry_event
                    daemon.motion_sequence = 2
                    daemon.motion_packets.append((2, [sample(14400), sample(19200), sample(24000)]))
                    daemon.telemetry_event = asyncio.Event()
                    old.set()
                elif len(frames) == 2:
                    raise ConnectionResetError()
            def close(self):
                pass

        await asyncio.wait_for(StatusServer(daemon).handle(reader, Writer()), 1)
        self.assertEqual([s["t"] for s in frames[0]["imu_batch"]], [0, 4800, 9600])
        self.assertEqual([s["t"] for s in frames[1]["imu_batch"]], [14400, 19200, 24000])

    async def test_stalled_client_does_not_replay_backlog(self):
        daemon = Daemon.__new__(Daemon)
        daemon.motion_sequence = 10
        daemon.motion_packets = deque((i, [sample(i * 14400)]) for i in range(1, 11))
        sequence, samples = daemon.motion_since(1)
        self.assertEqual(sequence, 10)
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0]["t"], 144000)
