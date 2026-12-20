import struct
import unittest

from app.protocol import BUTTONS, PACKET_SIZE, PacketDecodeError, decode_notification


def sample_packet():
    data = bytearray(PACKET_SIZE)
    for offset, timestamp in zip((0, 16, 32), (100, 200, 300)):
        struct.pack_into("<I6h", data, offset, timestamp, 1, -2, 3, -4, 5, -6)
    struct.pack_into("<3h", data, 48, -100, 200, -300)
    data[54:60] = bytes((1, 22, 33, 24, 0x03, 87))
    return bytes(data)


class ProtocolDecoderTests(unittest.TestCase):
    def test_decodes_three_imu_samples_without_guessing_units(self):
        result = decode_notification(sample_packet())
        self.assertEqual([s["timestamp_raw"] for s in result["samples"]], [100, 200, 300])
        self.assertEqual(result["samples"][0]["accelerometer_raw"], {"x": 1, "y": -2, "z": 3})
        self.assertEqual(result["samples"][0]["gyroscope_raw"], {"x": -4, "y": 5, "z": -6})
        self.assertFalse(result["scaling_verified"])

    def test_decodes_magnetometer_touchpad_buttons_and_battery(self):
        result = decode_notification(sample_packet())
        self.assertEqual(result["magnetometer_raw"], {"x": -100, "y": 200, "z": -300})
        self.assertEqual(result["touchpad"], {"state_raw": 1, "x_raw": 22, "y_raw": 33})
        self.assertTrue(result["buttons"]["trigger"])
        self.assertTrue(result["buttons"]["home"])
        self.assertFalse(result["buttons"]["back"])
        self.assertEqual(result["battery_percent"], 87)

    def test_rejects_wrong_packet_lengths(self):
        for payload in (b"", bytes(PACKET_SIZE - 1), bytes(PACKET_SIZE + 1)):
            with self.subTest(length=len(payload)):
                with self.assertRaises(PacketDecodeError):
                    decode_notification(payload)

    def test_out_of_range_battery_is_not_reported_as_percent(self):
        packet = bytearray(sample_packet())
        packet[59] = 255
        self.assertIsNone(decode_notification(packet)["battery_percent"])

    def test_unknown_button_bits_are_preserved(self):
        packet = bytearray(sample_packet())
        packet[58] = 0x80 | BUTTONS["trigger"]
        result = decode_notification(packet)
        self.assertTrue(result["buttons"]["trigger"])
        self.assertEqual(result["unknown_button_bits"], 0x80)


if __name__ == "__main__":
    unittest.main()
