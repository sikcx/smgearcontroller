# Project status

This repository targets the Samsung Gear VR Controller ET-YO324 on CachyOS Linux.

## Current packaged build

The latest known packaged build is a Python dashboard wrapper around the upstream `vrcontroller` daemon. It is not a standalone controller driver.

The dashboard build includes:
- Dark purple responsive interface with navigation for overview, Bluetooth, sensor studio, input mapping, calibration, air mouse, gamepad, SteamVR/OpenXR, profiles, appearance, logs and settings.
- Controls for the upstream user service (start, stop, restart, enable and disable).
- A command to run the upstream pairing flow.
- Bluetooth device scanning through BlueZ.
- A status query to the upstream daemon at `127.0.0.1:8765`.
- Local settings and profiles under `~/.config/gearvr-control-center/`.
- Viewing and editing `~/.config/vrcontroller/config.toml`.
- Reading the upstream service journal.
- A CachyOS-oriented install and launch flow.

## Not yet implemented or hardware-verified

The following must not be considered working features yet:
- A standalone ET-YO324 BLE driver.
- Verified parsing of controller IMU, touchpad, button and battery reports.
- Gyro air-mouse output.
- Virtual gamepad output through uinput.
- SteamVR/OpenVR/OpenXR runtime integration.
- Applying custom input mappings to live controller events.
- Physical-controller end-to-end testing and automated tests.

Some dashboard pages are planned-feature screens rather than completed integrations. Telemetry depends on the upstream daemon and has not been verified against the user's hardware.

## Next milestones

1. Run install and smoke tests on CachyOS.
2. Verify pairing and live telemetry with an ET-YO324 controller.
3. Document observed BLE reports and add parser tests.
4. Implement and test uinput-based mouse/gamepad output.
5. Validate VR runtime integration and document supported setups.

## Safety and scope

The dashboard is intended to bind to localhost only. Do not expose its control interface to an untrusted network.
