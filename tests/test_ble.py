import unittest
from types import SimpleNamespace

from app.ble import OCULUS_REMOTE_SERVICE, _device_row, is_likely_controller


class BleDiscoveryTests(unittest.TestCase):
    def test_recognizes_controller_name_variants(self):
        for name in ("ET-YO324", "Samsung Gear VR", "SM-R324", "Oculus remote"):
            with self.subTest(name=name):
                self.assertTrue(is_likely_controller(name, []))

    def test_recognizes_vendor_service_uuid(self):
        self.assertTrue(is_likely_controller("Unknown", [OCULUS_REMOTE_SERVICE.upper()]))

    def test_does_not_label_unrelated_devices(self):
        self.assertFalse(is_likely_controller("Wireless headphones", []))

    def test_device_row_preserves_advertisement_metadata(self):
        device = SimpleNamespace(address="AA:BB:CC:DD:EE:FF", name="Unknown")
        advertisement = SimpleNamespace(
            local_name="ET-YO324",
            service_uuids=[OCULUS_REMOTE_SERVICE],
            rssi=-48,
        )
        row = _device_row(device, advertisement)
        self.assertEqual(row["mac"], "AA:BB:CC:DD:EE:FF")
        self.assertEqual(row["rssi"], -48)
        self.assertTrue(row["likely_et_yo324"])


if __name__ == "__main__":
    unittest.main()
