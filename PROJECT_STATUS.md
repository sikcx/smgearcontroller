# Project status

## Desktop and daemon lifecycle

The GTK4 window and browser fallback use the same detached daemon controller.
Closing either UI leaves the daemon running. Only explicit controls start,
stop or restart a managed daemon. Existing external daemons and named user
services remain under their original owners. A crashed daemon is reported
and can be started explicitly. See [desktop notes](docs/DESKTOP.md).

Run both offline suites with `python -m unittest discover -s tests -v` and
`PYTHONPATH=daemon python -m pytest daemon/tests -q` after installing the
runtime dependencies and pytest. Systemd integration and physical input
release still require validation on the target Linux desktop.

## Feature status

| Feature | Status |
|---|---|
| Dashboard and daemon communication | Verified working |
| BLE controller connection | Verified working |
| Touchpad desktop cursor | Verified working |
| Physical buttons | Supported |
| ET-YO324 live telemetry and sensor values | Needs validation |
| Gyro air mouse | Timestamped processing implemented and tested offline; physical tuning needs validation |
| Standalone BLE driver | Not implemented |
| Virtual gamepad | Experimental opt-in implementation retained for compatibility; parked, not a current development priority |
| VR runtime bridge | Not implemented |

The bundled daemon uses Bleak for BLE transport. The standalone driver entry
refers to a separate driver implementation. Sensor units, timestamp semantics,
and touchpad coordinate packing still need validation.

## Implementation notes

The dashboard reads the daemon's local status stream and maintains a bounded
in-memory history. Optional dashboard keyboard and air-mouse outputs use
Linux uinput. Gyro motion integrates individual timestamped samples, with
explicit stationary calibration, configurable filtering and gap rejection.
Dashboard mapping profiles are stored locally and do not remap
the daemon's inputs. Gamepad settings are preferences only.

## Air-mouse control expansion (2026-12-21)

Added independent horizontal/vertical sensitivity, selectable X/Y/Z IMU axis routing, a configurable response-curve exponent, a maximum pointer-velocity cap, and physical trigger/touchpad-click mouse-button mappings (left/right/middle/disabled). Backend settings validation clamps numeric controls and validates button mappings. Basic gyro movement works on hardware. Responsiveness, smoothness and axis tuning still need work.

## Sensor analysis expansion (2026-12-21)

Added a rolling sensor-analysis API and live Sensor Status panel. It summarizes up to 180 recent packets with per-axis sample count, mean, standard deviation, minimum and maximum for gyroscope, accelerometer and magnetometer raw counts. It also estimates packet interval, timing jitter and large gaps. These are descriptive raw-count statistics only; they do not claim calibrated units or verified stationary detection. Physical-device validation remains outstanding.

## Latest feature expansion (2026-12-20)

Added the diagnostics API/UI, raw IMU baseline capture, saved reference offsets, gyro tuning preview, physical button monitor, gamepad preference tester, dashboard-local mapping profiles, bounded telemetry history, packet-rate statistics, a gyro trend chart, button event timeline, JSON/CSV capture export and full settings backup/restore. The dashboard includes optional uinput keyboard and air-mouse output. Gamepad settings and mapping profiles remain local preferences.

## Latest feature expansion (2026-12-21)

The full-control-suite branch now includes expanded runtime diagnostics: Python evdev availability, /dev/uinput node permissions, input-group membership, systemd user support, live controller-stream freshness, gyro output state and keyboard output state. The Diagnostics page also has a one-click JSON bundle export containing system checks, stream summary and up to 120 recent sensor/button samples. Bluetooth addresses and device identifiers are intentionally excluded from the bundle.

The keyboard engine and gyro uinput path are implemented. Basic gyro movement works, with responsiveness and smoothness still needing work. The gamepad page still stores preferences only; it does not create a virtual gamepad. Local mapping preferences are not applied to the upstream daemon.

## Validation status

Controller connection and touchpad cursor movement have been verified. Live telemetry and sensor values still need validation across hardware and firmware revisions.

## Air Mouse and touchpad usability upgrade (2026-12-22)

The native Air Mouse page now displays live raw gyro X/Y/Z meters and motion magnitude, alongside the existing tuning controls and presets. It includes a reset-to-defaults action. The Touchpad page now includes a live coordinate pad with a short recent movement trail, pointer-feel presets (Precision, Balanced, Fast, Raw), clear-trail and reset-defaults controls. Scrolling includes Slow, Normal and Fast speed presets. Touchpad and scroll settings are written through the existing validated TOML settings helper; the daemon must be restarted for those changes to take effect. These visual meters display raw telemetry and do not claim calibrated sensor units. Hardware feel and GTK rendering still need validation on the target desktop.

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


## Native session capture and export (2026-12-22)

The GTK session monitor now retains up to 600 recent status samples and can copy a JSON summary or flat CSV to the clipboard. The JSON report includes observed update counts, older-sample drop count and button-edge totals. Exports intentionally omit Bluetooth addresses; sensor values remain raw counts and status updates may be coalesced. This is a bounded in-memory capture, not a lossless BLE recording. Unit tests cover report structure, CSV fields, missing values and non-finite sensor values.


## Session report analysis (2026-12-22)

JSON session exports now include per-axis raw gyroscope and accelerometer sample counts, min/max/mean/population standard deviation, plus sampled desktop update duration and interval statistics. These are deliberately labelled as sampled status-stream statistics, not BLE packet-loss or calibrated sensor claims. Added tests cover normal intervals, sensor summaries, missing values and invalid timestamps.

Session JSON also includes a button press/release timeline reconstructed from retained status samples. It is explicitly labelled as observed status-stream transitions, not a lossless physical button event log.

## Session data-quality diagnostics (2026-12-22)

Session JSON summaries now report valid/invalid timestamps, duplicate and out-of-order timestamp steps, and desktop status-update pauses longer than one second. The longest pause is included for troubleshooting. These checks describe the retained desktop sample sequence only; they do not claim BLE packet loss or controller faults. Added unit tests for timestamp anomalies and long pauses.

## Desktop connection session tracking (2026-12-22)

The native dashboard now tracks observed controller connection periods, displays current connection uptime, and counts transitions from connected to disconnected during the current app run. A lost status stream ends the active period and records the reported error as the last reason. Counts are session-local and reflect observed status changes, not a guaranteed BLE disconnect event log. Added unit tests for uptime, transition counting and stream errors.

The connection monitor also shows the most recent observed connection event/reason and provides a reset control for its session-local counters. Resetting while connected starts a fresh uptime measurement without disconnecting the controller.


## Native gyro drift and noise monitor (2026-12-22)

The native Air Mouse page now maintains a bounded 120-sample rolling estimate of per-axis raw gyro mean (bias estimate) and population standard deviation (noise sigma). A conservative sample/noise hint and manual reset are provided. This is read-only telemetry: it does not change saved calibration or pointer movement, and all values remain raw counts. Added unit tests for empty/collecting states, stationary bias, noisy variation, bounded history, reset and invalid values. Physical-device threshold validation remains pending.


## Event timeline and calibration feedback (2026-12-22)

- Desktop status snapshots now include the daemon's bounded recent virtual output event history (maximum 40 events).
- Native Controller → Output event log shows local timestamps and PRESS/RELEASE/REPEAT states. These are virtual output events, not a lossless raw physical-button log.
- Successful calibration now reports sample count and maximum per-axis P90 spread for gyro and accelerometer, explicitly labelled as raw counts.
- Added a 60-item product/engineering idea bank at docs/IDEA-BANK.md. It separates proposals from implemented features and retains the stable Python BLE/no undocumented-write rules.
- Physical ET-YO324 validation remains pending.


## Offline gesture recognition core (2026-12-22)

Added app/gesture_recognition.py with pure tap, hold and four-direction swipe classification. It accepts timestamped contact samples, validates thresholds and resets on invalid or backwards-clock data. Unit tests cover classification and reset behaviour. It is intentionally not wired into live touchpad input: the controller's contact semantics and coordinate scaling still require physical validation. App version is 0.4.9.


## GVR Control Deck 0.5.0 feature suite (2026-12-22)

- Added an explicit opt-in uinput gamepad. It is never created during startup; physical buttons map to gamepad buttons and touchpad coordinates map to the left stick. Device cleanup runs on disable, window close and output failure. Steam/SDL acceptance and physical stick feel remain to be tested.
- Added a gesture action editor with a strict allowlist and persistent configuration. Live gesture execution remains disabled until raw contact transitions and coordinate semantics are validated.
- Added per-application Air Mouse profiles with X11/xdotool process detection, automatic profile apply and restoration of prior settings on app change. Wayland reports unavailable instead of guessing.
- Added five-second calibration progress, unique sample count and the existing stationary-quality/P90 raw spread report.
- Added Steam, SteamCMD, SDL2/SDL3, session/display and uinput permission diagnostics.
- Added a reconnect control that requests restart through the existing daemon owner; no second BLE client is started and external owners are not killed.
- Added a native controller diagram with live observed button highlights.
- Added complete JSON backup/restore using the existing validated local backup API plus gesture, application, gamepad and theme state.
- Physical controller, Steam/SDL and desktop-session validation remains pending. The stable Python BLE path is unchanged.


## Calibration history and setup readiness (2026-12-22)

Added a local rolling history of the 10 most recent successful calibration captures.
The native Calibration guide can inspect gyro/accelerometer offsets and stationary
P90 spread, and explicitly restore a selected snapshot. Added validation and tests
for history retention, invalid snapshots and restore selection.

Added a non-invasive first-run readiness panel to Diagnostics. It checks Python,
Bleak, optional evdev, BlueZ plus system D-Bus, desktop session and observed daemon
state. It does not start services, install packages or open BLE connections.

Virtual gamepad work is parked; existing opt-in code remains for compatibility.
The active roadmap is focused on the physical controller, Air Mouse, touchpad,
calibration, sensor analysis and Bluetooth reliability.


## Controller-focused pass 2 and 3 (2026-12-22)

- Added an optional Air Mouse motion clutch bound to a physical controller button.
  Holding it pauses pointer motion and resets gyro integration; release starts from
  a fresh sample to prevent cursor jumps. The setting is validated, included in
  Air Mouse profiles and defaults safely to disabled. Older profiles are migrated
  in memory with current defaults.
- Added touchpad range diagnostics to the live preview: observed X/Y min/max,
  coverage percentage and UI sample count. Invalid/out-of-range samples are
  ignored by the tracker, and the clear action resets both the trail and range.
- Added unit tests for clutch validation, pause/re-anchor behavior, profile
  compatibility and touchpad range tracking.
- Added Python source compilation to CI.
- Virtual gamepad remains parked; no new gamepad or Steam/SDL features were added.


## Version 0.6.0 (2026-12-22)

The application version is now 0.6.0. This is a minor pre-1.0 feature release
covering the read-only 30-point controller health report and the latest
controller diagnostics work. The About page reads this value directly from
`app/version.py`; no separate manual UI version needs to be maintained.


## GVR Control Deck 0.7.0 — controller health assessment (2026-12-23)

- Added a cautious health-assessment layer over the existing 30-point read-only report.
- Findings distinguish warnings from missing/unknown information and include practical next steps for connection, stream freshness, low battery, sensor availability and calibration.
- Added a copy-report action so the complete assessment and raw observed diagnostics can be pasted into support requests.
- Report text includes the application version. The feature uses only telemetry already collected by the desktop UI; it does not create another BLE connection or emit controller input.
- Missing telemetry is explicitly treated as limited information rather than proof of hardware failure.
- Physical ET-YO324 validation remains outstanding.


## GVR Control Deck 0.8.0 — battery history

- Added a bounded read-only battery history to the native Session monitor.
- Displays observed minimum/maximum and net percentage change.
- Shows a rough percentage-per-hour trend only after at least five minutes
  between changed reported levels; missing and invalid readings are ignored.
- Reset session capture clears the battery history.
- Added unit tests for validation, bounded retention, reset and rate gating.
- The estimate uses the controller's reported integer percentage and is not a
  battery-health test or remaining-runtime prediction. Physical-device validation
  remains outstanding.
