# Gear VR Control Center — Full Feature Programme

Target hardware: Samsung Gear VR Controller ET-YO324 / SM-R324 on CachyOS.

This document is the implementation checklist for the expanded control centre. A feature is **not implemented** merely because it appears here or in the UI. Hardware-dependent features must be validated against real controller packets before being marked complete.

## Feature status

| Feature | Status |
|---|---|
| Dashboard and daemon communication | Verified working |
| BLE controller connection | Verified working |
| Touchpad desktop cursor | Verified working |
| Physical buttons | Supported |
| ET-YO324 live telemetry and sensor values | Needs validation |
| Gyro air mouse | Basic movement works; responsiveness and smoothness need reworking |
| Standalone BLE driver | Not implemented |
| Virtual gamepad | Experimental opt-in uinput device; button and touchpad mapping added; Steam validation pending |
| VR runtime bridge | Not implemented |

The bundled daemon uses Bleak for BLE transport. The standalone driver
milestone refers to a separate driver implementation.

## Existing functionality

- [x] Localhost-only dashboard and upstream daemon status bridge.
- [x] Bluetooth discovery and upstream pairing command.
- [x] Live upstream SSE telemetry mirror and bounded packet history.
- [x] Raw sensor, touchpad and physical-button displays in the dashboard.
- [ ] Validate ET-YO324 live telemetry and sensor values on hardware.
- [ ] Validate timestamped gyro air-mouse responsiveness and smoothness on hardware.
- [x] Calibration capture and saved median reference offsets.
- [x] JSON/CSV telemetry export and settings/profile backup.
- [x] Diagnostics, daemon config editor and local preference profiles.
- [ ] Physical end-to-end validation of the current gyro output and all sensor interpretations.

## Motion and air-mouse suite

- [x] Independent horizontal and vertical sensitivity.
- [x] Configurable response-curve exponent.
- [x] Adjustable maximum pointer speed and angular-rate rejection.
- [x] Explicit stationary bias capture with a raw-count stability gate.
- [x] Read-only rolling drift estimate and per-axis noise sigma in the native Air Mouse page; corrected-rate display remains deferred until its output semantics are validated.
- [ ] One-click recenter and explicit calibration countdown.
- [x] Calibration sample count and per-sensor P90 spread feedback after a successful stationary capture; calibration redo remains manual.
- [ ] Deadzone modes: fixed, adaptive noise-floor and disabled.
- [ ] Low-latency preset for the separate smoothing and response controls.
- [ ] Verify axis mapping and inversion on physical hardware. Raw-axis selection is available.
- [ ] Optional pointer acceleration toggle and per-profile tuning.
- [ ] Mouse button mapping and click/hold actions, with a clear emergency disable.
- [ ] Motion pause toggle and global hotkey, where desktop permissions allow it.

## Keyboard and shortcut engine

- [x] Virtual keyboard output through a separate Linux uinput device.
- [x] Allowlisted letters, digits, function keys, navigation, modifiers, media keys and punctuation.
- [x] Bind trigger, touchpad click, home, back and volume buttons independently.
- [x] Hold key and multi-key shortcut chords such as Ctrl+C and Alt+Tab.
- [x] Per-button Hold, Tap, Double-tap, Long press, Toggle and Hold + repeat modes.
- [x] One-click common shortcut presets and clear-all control.
- [x] Live output status and active-key visibility.
- [x] Emergency release with a safety latch that waits for all physical buttons to be released.
- [ ] Verify every button name and timing behaviour against live ET-YO324 packets on CachyOS.
- [ ] Add user-defined multi-step text/macros after reliable key timing and layout selection are tested.

## Controller input suite

- [x] Bounded recent virtual input event viewer with timestamps and press/release/repeat labels; physical packet-level completeness still needs hardware validation.
- [ ] Editable mappings for trigger, home, back, click and volume buttons.
- [ ] Short press, long press, double press and repeat actions.
- [ ] Chorded button combinations with conflict detection.
- [x] Editable gesture-to-action binding editor with strict action allowlist and persistent settings; live execution remains gated on packet/contact validation.
- [ ] Scroll mode with direction, speed and acceleration controls.
- [x] Per-application Air Mouse profiles with X11 process detection, automatic apply and saved-setting fallback; Wayland auto detection unavailable.
- [ ] Mapping import/export and profile cloning.
- [ ] Apply mappings through a supported uinput layer or upstream daemon configuration; do not imply local-only profiles are active mappings.

## Virtual gamepad

- [x] Virtual gamepad uinput device, opt-in and independently enabled; never created on startup.
- [ ] Verified button/axis layout and selectable presets.
- [ ] Touchpad-to-stick tuning modes (absolute position and relative movement).
- [ ] Configurable stick deadzone and sensitivity; response curve remains pending.
- [x] Physical button remapping editor with unmapped option and restore-defaults action.\n- [ ] Chord actions.
- [x] Device lifecycle cleanup on disable, shutdown and output errors.
- [x] Read-only Steam, SDL2/SDL3, session type and uinput permission checks; real Steam/SDL testing pending.
- [ ] No automatic creation of a virtual device until the user enables it.

## Sensor laboratory and diagnostics

- [ ] Live three-axis accelerometer, gyroscope and magnetometer plots.
- [x] Rolling raw-count noise/stability statistics (mean, standard deviation, min/max per axis).
- [x] Packet interval, timing jitter and gap estimates over a bounded rolling window.
- [ ] Sensor range, saturation and timestamp diagnostics.
- [ ] Packet-rate, gaps, stale-stream detection and latency estimates.
- [ ] Raw packet hex/field inspector with decoder-version annotation.
- [ ] Touchpad coordinate visualizer with observed bounds and calibration.
- [ ] Calibration comparison, history and reset.
- [x] Privacy-conscious diagnostic bundle export (JSON, system/software checks, live stream summary and recent sensor/button samples; Bluetooth identifiers omitted).
- [ ] Session recorder with start/stop, bounded storage and CSV/JSON export.
- [ ] Clear warning when values are raw or their units are not verified.

## Bluetooth and daemon reliability

- [ ] Connection lifecycle state machine and clear owner of the BLE connection.
- [x] Native reconnect request delegates to the existing daemon owner; no second BLE client is created. Retry policy remains daemon-owned.
- [ ] Stale connection detection and recoverable error messages.
- [ ] Pair/connect/disconnect controls that delegate to the one supported daemon path.
- [ ] Battery display only when the upstream source provides a verified value.
- [ ] Daemon startup and shutdown diagnostics; never launch a second BLE owner.
- [ ] Optional user-service setup and autostart, with explicit confirmation.
- [ ] Connection and battery notifications where desktop notification support exists.

## Desktop and application integration

- [ ] System tray applet with connect state, gyro toggle, pause and quit.
- [ ] Global hotkeys with collision detection and permission checks.
- [ ] Start minimized and launch-at-login options.
- [ ] Per-application profiles with explicit app matching and safe fallback.
- [ ] Steam Input / SDL integration research and compatibility tests.
- [ ] SteamVR/OpenVR/OpenXR bridge as a separate experimental milestone, only after stable input devices exist.

## Interface and quality-of-life

- [ ] Feature-focused home dashboard and controller status card.
- [x] Native live controller diagram with observed button highlights.
- [ ] Reusable control widgets, searchable settings and tooltips.
- [ ] Light/dark/high-contrast themes and reduced-motion option.
- [ ] Sensible presets: Precision, Balanced, Fast and Disabled.
- [x] Native complete JSON backup/restore for settings, daemon config, Air Mouse profiles, calibration and experimental feature state.
- [ ] Reset-to-default per feature and full settings validation.
- [ ] Keyboard navigation, accessible labels and responsive layout.
- [ ] Clear feature labels: Working, Experimental, Needs hardware test, Not available.

## Engineering and validation

- [ ] Unit tests for filters, bias estimator, response curves, mappings and profile migration.
- [ ] API validation and bounds tests for every new setting.
- [ ] UInput lifecycle tests using a mock device.
- [ ] Frontend tests for settings load/save and feature state.
- [ ] CI smoke tests on every push and pull request.
- [ ] Hardware test checklist with captured packet fixtures (redacted of device identifiers).
- [ ] Keep the dashboard bound to 127.0.0.1; do not expose its control API to a network.
- [ ] Never issue undocumented BLE writes or firmware commands.

## Delivery order

1. Stabilise gyro drift: validate timestamp handling, raw bias, calibration quality, adaptive noise floor and emergency disable.
2. Complete motion controls: independent axes, curves, speed limits, presets and live diagnostics.
3. Refine button and touchpad mappings. Desktop cursor movement and physical-button support are available.
4. Implement opt-in virtual gamepad and verify Steam/SDL compatibility.
5. Improve Bluetooth lifecycle and daemon recovery without opening a second BLE connection.
6. Add tray, hotkeys and per-application profiles.
7. Investigate VR runtime integration after the controller input path is stable.

## Release rule

Only mark a feature complete after its code, tests and required hardware validation exist. UI controls that only save preferences must be labelled as preferences, not as active controller functionality.


## Additional diagnostics expansion

- [x] Live checks for Python evdev, `/dev/uinput` permissions, input-group membership, systemd user support, controller stream freshness, gyro output and virtual keyboard state.
- [x] One-click diagnostic bundle export with recent packet samples and no Bluetooth address/device identifiers.
- [ ] Validate the expanded diagnostics and exported bundle on CachyOS with the physical ET-YO324.


## Sensor analysis expansion

- [x] Live rolling analysis for gyroscope, accelerometer and magnetometer raw counts.
- [x] Per-axis sample count, mean, standard deviation, minimum and maximum.
- [x] Packet interval, timing jitter and gap estimates; all outputs remain explicitly uncalibrated.
- [ ] Compare stationary noise windows across repeated calibration sessions on physical hardware.


## Air-mouse control expansion

- [x] Independent horizontal and vertical sensitivity controls.
- [x] Configurable response-curve exponent.
- [x] Selectable horizontal/vertical IMU axis routing (X/Y/Z).
- [x] Maximum pointer velocity cap to constrain sudden movement.
- [x] Configurable trigger and touchpad-click mouse buttons (left/right/middle/disabled).
- [x] Backend bounds validation for all new tuning values and mouse-button mappings.
- [ ] Verify axis direction, response curve feel, speed cap and button edges with the physical controller on Wayland.


## Native gyro drift monitor (2026-12-22)

- [x] Bounded 120-sample rolling mean and population standard deviation for raw gyro axes.
- [x] Read-only quality hint (collecting, steady, variable or noisy) and manual sample-window reset.
- [x] Unit tests for empty data, stationary bias, variation, bounded history and invalid values.
- [ ] Validate thresholds and display behaviour against physical ET-YO324 sessions. These raw-count estimates do not modify calibration or pointer output.


## Event log and calibration feedback (2026-12-22)

- [x] Expose the daemon's bounded recent virtual output events through the localhost-only desktop snapshot.
- [x] Native timestamped event log with press/release/repeat labels and clear control.
- [x] Calibration completion reports sample count and maximum per-axis P90 spread for gyro and accelerometer raw counts.
- [ ] Validate event labels and calibration feedback against a physical controller session.

See [IDEA-BANK.md](IDEA-BANK.md) for 60 additional feature proposals and a staged build order.


## Gesture recognition core (2026-12-22)

- [x] Add a pure offline classifier for tap, hold and four directional swipes with bounded thresholds and invalid/backwards-clock handling.
- [x] Unit tests for gesture classes, slop, invalid samples and timestamp re-anchoring.
- [ ] Do not connect the classifier to live controller input until touch contact semantics and coordinate scaling are validated on the ET-YO324.


## Native feature suite release 0.5.0 (2026-12-22)

- [x] Explicit Enable/Disable virtual gamepad lifecycle. Physical controller buttons map to gamepad buttons; touchpad position maps to the left stick. The device is not created on startup. Steam/SDL acceptance still needs hardware validation.
- [x] Gesture action editor with validated persistent bindings. Execution is intentionally disabled until the live touchpad contact stream is validated; this avoids triggering actions from coalesced or missed samples.
- [x] Per-application Air Mouse profile storage and automatic X11 process matching through xdotool, with previous settings restored on app change. Wayland reports detection unavailable rather than guessing.
- [x] Calibration capture progress and sample count; the stationary-quality gate and raw-count P90 summary remain in force.
- [x] Steam/SDL2/SDL3 executable/library and /dev/uinput permission diagnostics.
- [x] Reconnect control requests a restart through the existing daemon owner. It never launches a second BLE client or kills an external owner.
- [x] Native controller illustration highlights observed button states.
- [x] Complete backup/restore adds gesture, application and gamepad configuration to existing settings, daemon config, profiles and calibration export.

## Hardware validation still required

- [ ] Verify the virtual gamepad appears and behaves correctly in SDL and Steam Input on CachyOS.
- [ ] Validate touchpad-to-stick direction, range and deadzone on the physical ET-YO324.
- [ ] Validate X11 profile switching under real app focus changes; test Wayland fallback.
- [ ] Validate Bluetooth recovery on dashboard-owned and externally-owned daemon setups.
- [ ] Connect gesture action execution only after raw touch contact down/up and coordinate scaling are validated.

## Roadmap priorities — virtual controller baseline and next improvements

The current baseline remains an explicit opt-in uinput gamepad: physical buttons map to gamepad buttons and the touchpad maps to the left stick. No gyro camera/right-stick mapping is enabled in the application.

### Next implementation milestones

- [x] **Virtual gamepad live test panel** — show live mapped buttons and left-stick values while the opt-in device is enabled.
- [ ] **Controller layout presets** — generic gamepad and Xbox-style layouts, with a clear display of each physical-to-virtual mapping.
- [x] **Button remapping editor** — remap trigger, touchpad click, home, back and volume buttons, including unmapped and restore-defaults.
- [ ] **Touchpad stick tuning** — adjustable deadzone and sensitivity are implemented; axis inversion, response curve and dedicated preview remain pending.
- [ ] **Game/application profiles** — save separate button and stick settings per executable, show the active profile and provide a manual override.
- [ ] **Gamepad diagnostics** — report whether uinput is writable, whether the virtual device exists, and whether SDL can enumerate it; distinguish detected from verified.
- [ ] **Steam Input validation guide** — a short in-app checklist for restarting Steam, checking controller enumeration and avoiding duplicate input.
- [ ] **Calibration wizard improvements** — guided stillness countdown, progress, retry, preview and explicit save; never silently replace existing calibration.
- [ ] **Connection recovery panel** — visible connection stages, stale-stream warning and retry countdown delegated to the existing daemon owner.
- [ ] **Profile backup improvements** — export/import individual gamepad profiles and validate compatibility before applying.
- [ ] **Accessibility presets** — configurable reduced-button layouts, larger deadzones and simplified mappings, all user-editable.
- [ ] **Release verification page** — show app version, commit, test results and separate software-test status from physical-controller validation.

### Build sequence

1. Verify the existing opt-in gamepad lifecycle and button/touchpad mapping with an SDL test panel.
2. Add layout presets and editable button mappings.
3. Add touchpad deadzone/sensitivity/response tuning with preview and tests.
4. Add per-game profiles and profile import/export.
5. Improve calibration and Bluetooth recovery visibility.
6. Finish accessibility, release-health and hardware-validation checklists.

Every gamepad enhancement must preserve the opt-in device lifecycle, release all held inputs on disable/error/shutdown, and remain clearly labelled experimental until tested on the physical ET-YO324 and confirmed in SDL/Steam.
