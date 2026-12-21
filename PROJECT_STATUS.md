# Project status

## Current dashboard supervision

The dashboard tracks ownership of its daemon and leaves existing external
daemons and named user services under their original owners. Dashboard-owned
processes use a transient user service when available, with a local supervisor
as fallback. The dashboard stays available after a crash, retries owned
processes up to three times, and reports supervision state in the overview.
External status failures never trigger a restart or stop of the external process.

Run both offline suites with `python -m unittest discover -s tests -v` and
`PYTHONPATH=daemon python -m pytest daemon/tests -q` after installing the
runtime dependencies and pytest. Systemd integration and physical input
release still require validation on the target Linux desktop.

## Earlier implementation notes

Target: Samsung Gear VR Controller **ET-YO324 / SM-R324**, CachyOS Linux.

## Bundled daemon telemetry integration

The dashboard now consumes the upstream `vrcontroller` daemon's local Server-Sent Events endpoint at `http://127.0.0.1:8765/events`. It does not open a second BLE connection. The dashboard backend mirrors the daemon snapshot, normalizes its IMU/touch/button data for the existing visualizations, and keeps a bounded 600-packet in-memory history. The sensor page, calibration capture and recorder now use this shared stream.

The bundled daemon in `daemon/vrcontroller` remains responsible for BLE pairing, connection, stream-start commands, keepalive and uinput events. The dashboard's former direct BLE session remains in the code for reference but is no longer used by the sensor page or recorder. The daemon status page is still available at `http://127.0.0.1:8765/`.

## Current repository state

The repository contains a Python localhost dashboard, a responsive web interface, CachyOS install/launch scripts, ET-YO324 protocol research notes, offline tests, and a bundled `vrcontroller` BLE/uinput daemon based on the upstream MIT project.

### Implemented in this repository

- Responsive dark-violet GUI with overview, Bluetooth, sensor-status, input-reference, calibration, air-mouse, gamepad, profiles, daemon-config and logs pages.
- Daemon controls: start/stop/restart dashboard-owned processes. Existing named services remain externally managed; enable/disable requires a service.
- Upstream pairing command.
- Passive BLE discovery via Bleak, including RSSI, advertised service UUIDs and likely-controller matching; `bluetoothctl` fallback remains available.
- Explicit opt-in BLE GATT connection and notification subscription to the documented data characteristic; no vendor writes or stream-start commands are sent.
- Local telemetry API and raw notification panel, with packet count, provisional battery/button/touch fields and decoder output.
- Daemon status-page reachability check, status excerpt and live SSE telemetry bridge (no duplicate BLE connection).
- TOML config read/write.
- Saved dashboard mapping profiles for six controller inputs (stored locally, not applied to upstream daemon).
- Stationary raw IMU baseline capture and persisted accelerometer/gyroscope reference offsets (not applied to daemon).
- Gyro sensitivity/smoothing/axis-inversion preview using raw unitless samples; no OS pointer events.
- Physical button-state monitor and gamepad layout/deadzone preferences; no virtual uinput device is created.
- System diagnostics for Python, Bleak, bluetoothctl, /dev/uinput and daemon reachability.
- Bounded 600-packet in-memory history mirrored from the upstream daemon SSE stream, with packet rate and session uptime.
- Telemetry recorder page with raw gyro trend chart, button transition timeline and JSON/CSV capture export, sourced from the upstream daemon.
- Raw touchpad-byte position preview and BLE packet-rate/session-uptime indicators.
- Full settings/profile/calibration/daemon-config JSON backup and restore.
- Dashboard preference/profile persistence.
- Recent daemon logs from journald or the dashboard-managed process log.
- Local-only HTTP binding at `127.0.0.1:8766`.
- Removed wildcard CORS and bounded JSON POST bodies to 64 KiB.
- Offline smoke tests for Python syntax, dashboard page presence and key API safety properties.
- Provisional pure-Python 60-byte notification decoder returning raw IMU, magnetometer, touchpad, button and battery fields.
- Synthetic packet tests for decoder length checks, signed sensor values, button masks and invalid battery values.
- GitHub Actions workflow configured to run the smoke tests.

### Not implemented or not verified

- Physical end-to-end validation of bundled daemon reconnect and stream watchdog behaviour.
- Physical end-to-end validation of the new upstream SSE bridge on the user's machine.
- Verified touchpad coordinate packing and calibrated IMU physical units.
- Gyro orientation/air-mouse OS pointer output (only a raw preview exists).
- Virtual gamepad device and uinput event output.
- Applying dashboard mapping profiles to the upstream daemon.
- Applying saved calibration offsets to the live sensor stream; saved offsets are reference-only.
- SteamVR/OpenVR/OpenXR integration.
- Physical-controller end-to-end test on CachyOS.
- Passing CI run has not yet been observed.
- BLE discovery has not been tested with the user's physical controller or all CachyOS Bluetooth adapter backends.

The sensor page shows passive raw BLE notifications when a direct BLE session is connected. Calibration offsets are reference-only; air-mouse and gamepad pages remain tuning/monitoring tools without OS-level event injection. See `docs/ET-YO324-PROTOCOL-NOTES.md` for public protocol research and the proposed implementation sequence.

## Next milestones

1. Confirm the smoke-test workflow passes.
2. Capture real notifications from the target ET-YO324 firmware and compare them with the provisional decoder.
3. Confirm field offsets, timestamp semantics, coordinate packing and sensor scales against captured packets.
4. Capture real notifications from the target firmware and verify the decoder against those captures.
5. Determine the correct firmware-specific stream-start handshake and implement it only after confirming its acknowledgement behaviour.
6. Implement gyro orientation and optional uinput output behind explicit enable/disable controls.
7. Validate all features against a physical ET-YO324 on CachyOS.
8. Investigate VR runtime integration only after stable controller input is proven.

## Air-mouse control expansion (2026-12-21)

Added independent horizontal/vertical sensitivity, selectable X/Y/Z IMU axis routing, a configurable response-curve exponent, a maximum pointer-velocity cap, and physical trigger/touchpad-click mouse-button mappings (left/right/middle/disabled). Backend settings validation clamps numeric controls and validates button mappings. These are code-level implementations only; physical button edges, tuning feel and Wayland pointer behaviour still need validation.

## Sensor analysis expansion (2026-12-21)

Added a rolling sensor-analysis API and live Sensor Status panel. It summarizes up to 180 recent packets with per-axis sample count, mean, standard deviation, minimum and maximum for gyroscope, accelerometer and magnetometer raw counts. It also estimates packet interval, timing jitter and large gaps. These are descriptive raw-count statistics only; they do not claim calibrated units or verified stationary detection. Physical-device validation remains outstanding.

## Latest feature expansion (2026-12-20)\n\nAdded the diagnostics API/UI, raw IMU baseline capture, saved reference offsets, gyro tuning preview, physical button monitor, gamepad preference tester, dashboard-local mapping profiles, bounded telemetry history, packet-rate statistics, a gyro trend chart, button event timeline, JSON/CSV capture export and full settings backup/restore. These features are implemented as local UI/API workflows but do not claim OS-level mouse/gamepad output or daemon remapping.\n\n## Latest feature expansion (2026-12-21)

The full-control-suite branch now includes expanded runtime diagnostics: Python evdev availability, /dev/uinput node permissions, input-group membership, systemd user support, live controller-stream freshness, gyro output state and keyboard output state. The Diagnostics page also has a one-click JSON bundle export containing system checks, stream summary and up to 120 recent sensor/button samples. Bluetooth addresses and device identifiers are intentionally excluded from the bundle.

The keyboard engine and gyro uinput path are implemented in code but remain hardware-unverified. The gamepad page still stores preferences only; it does not create a virtual gamepad. Local mapping preferences are not applied to the upstream daemon.

## Validation status

No physical ET-YO324 test has been performed by this repository's maintainers in this environment. Protocol details are attributed to external public references and must be checked against real hardware and firmware revisions.

## Security

The dashboard is intended for localhost use only. Keep it bound to `127.0.0.1`; do not expose its command API to untrusted networks.


## Input activity radar (2026-12-21)

Added a live Sensor Status panel that derives button press edges from the dashboard's existing shared-daemon history. It reports total presses in a rolling 30-second window, most-used button, time since last press, currently held buttons, and per-button activity share. It is a read-only monitor; it does not alter mappings or send controller commands. Physical-device behaviour and browser rendering still need validation.


## Gyro calibration noise report (2026-12-21)

The air-mouse calibration flow now reports per-axis gyroscope standard deviation (sigma) in raw counts from the captured sample set. This gives users a simple indication of motion/noise during the capture; it does not apply an arbitrary pass/fail threshold or claim calibrated physical units. Updated the UI copy to match the actual five-second capture. Runtime and hardware validation remain pending.


## Emergency output stop (2026-12-21)

Added a dashboard emergency-stop control that disables virtual air-mouse and keyboard output, releases active virtual mouse buttons and keyboard keys, closes the virtual input devices, and suspends keyboard output until the controller buttons are released. It deliberately leaves the upstream Bluetooth daemon running. Runtime and physical-device validation remain pending.


## Live stream watchdog (2026-12-21)

Added read-only stream freshness metrics to the sensor analysis endpoint and Sensor Status page. The watchdog reports the age of the latest packet, packets received in the last ten seconds, and a simple live/delayed/stale/no-data state. Thresholds are descriptive (live up to 3 seconds, delayed up to 10 seconds, stale beyond 10 seconds). It does not initiate reconnects or create another BLE connection. Runtime and hardware validation remain pending.


## Gyro drift and noise monitor

The Sensor Status page now reports a rolling raw gyro bias estimate (per-axis mean and vector magnitude) and per-axis noise sigma from the same recent daemon history used by the stream watchdog. The quality label is a conservative sample/noise indicator, not a calibrated motion-quality score. These values are diagnostic only: no raw-unit conversion, bias subtraction, or automatic controller movement correction is performed. Hardware validation and threshold tuning remain pending.
