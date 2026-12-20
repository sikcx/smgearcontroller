# Project status

Target: Samsung Gear VR Controller **ET-YO324 / SM-R324**, CachyOS Linux.

## Current repository state

The repository contains a Python localhost dashboard, a responsive web interface, CachyOS install/launch scripts, ET-YO324 protocol research notes, offline smoke tests and a GitHub Actions workflow. The app wraps the existing upstream `vrcontroller` daemon; it is not a standalone driver.

### Implemented in this repository

- Responsive dark-violet GUI with overview, Bluetooth, sensor-status, input-reference, calibration, air-mouse, gamepad, profiles, daemon-config and logs pages.
- Daemon user-service controls: start, stop, restart, enable and disable.
- Upstream pairing command.
- Passive BLE discovery via Bleak, including RSSI, advertised service UUIDs and likely-controller matching; `bluetoothctl` fallback remains available.
- Daemon status-page reachability check and status excerpt.
- TOML config read/write.
- Dashboard preference/profile persistence.
- Recent user-service journal view.
- Local-only HTTP binding at `127.0.0.1:8766`.
- Removed wildcard CORS and bounded JSON POST bodies to 64 KiB.
- Offline smoke tests for Python syntax, dashboard page presence and key API safety properties.
- Provisional pure-Python 60-byte notification decoder returning raw IMU, magnetometer, touchpad, button and battery fields.
- Synthetic packet tests for decoder length checks, signed sensor values, button masks and invalid battery values.
- GitHub Actions workflow configured to run the smoke tests.

### Not implemented or not verified

- Direct BLE connection/notification transport and automatic reconnect.
- A native ET-YO324 BLE transport and automatic reconnect.
- Structured live touchpad, button, battery and IMU telemetry in the dashboard.
- Gyro orientation/air-mouse output.
- Virtual gamepad through uinput.
- Live custom mapping application.
- Calibration UI or calibration algorithm.
- SteamVR/OpenVR/OpenXR integration.
- Physical-controller end-to-end test on CachyOS.
- Passing CI run has not yet been observed.
- BLE discovery has not been tested with the user's physical controller or all CachyOS Bluetooth adapter backends.

The sensor, calibration, air-mouse and gamepad pages are honest placeholders or links to upstream status information, not completed features. See `docs/ET-YO324-PROTOCOL-NOTES.md` for public protocol research and the proposed implementation sequence.

## Next milestones

1. Confirm the smoke-test workflow passes.
2. Capture real notifications from the target ET-YO324 firmware and compare them with the provisional decoder.
3. Confirm field offsets, timestamp semantics, coordinate packing and sensor scales against captured packets.
4. Add a GATT connection and notification layer with acknowledgement-aware streaming and reconnect handling.
5. Expose verified structured telemetry to the dashboard.
6. Implement gyro orientation and optional uinput output behind explicit enable/disable controls.
7. Validate all features against a physical ET-YO324 on CachyOS.
8. Investigate VR runtime integration only after stable controller input is proven.

## Validation status

No physical ET-YO324 test has been performed by this repository's maintainers in this environment. Protocol details are attributed to external public references and must be checked against real hardware and firmware revisions.

## Security

The dashboard is intended for localhost use only. Keep it bound to `127.0.0.1`; do not expose its command API to untrusted networks.
