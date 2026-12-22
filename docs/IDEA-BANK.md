# GVR Control Deck — Idea Bank

A living backlog for the ET-YO324 Gear VR controller on CachyOS. Ideas are proposals, not implemented features. Hardware-dependent items stay experimental until packet semantics and real-device behaviour are verified.

## Input and interaction

1. **Gesture studio** — learn tap, double-tap, hold, directional swipe and two-stage swipe from recorded touchpad traces; preview recognition before enabling it.
2. **Gesture-to-action profiles** — assign verified gestures to desktop actions, with per-gesture enable switches and a global panic-disable.
3. **Button event timeline** — filter press/release/repeat events, inspect timestamps and export a privacy-safe trace.
4. **Chord editor** — build combinations from physical buttons, detect overlapping/conflicting bindings and show a human-readable conflict report.
5. **Layered mappings** — hold a chosen modifier button to temporarily switch the meaning of other buttons.
6. **Tap-to-click options** — optional tap, double-tap and tap-and-drag only after touchpad contact semantics are confirmed.
7. **Per-button debounce settings** — configurable press/release stability windows with measured latency shown.
8. **Accessibility mapping pack** — large-button, one-handed and reduced-chord presets; all mappings remain editable.
9. **Per-app mapping profiles** — match exact executable names, display the active profile and use an explicit safe fallback when focus changes.
10. **Profile compare and merge** — side-by-side changes, restore individual sections and avoid overwriting unrelated settings.

## Motion and pointer

11. **Calibration wizard v2** — countdown, stillness gate, sample progress, per-axis spread, retry and explicit save confirmation.
12. **Adaptive deadzone visualizer** — compare fixed deadzone with measured stationary noise; never silently change the active value.
13. **Motion trace replay** — replay recorded sensor samples into the math engine offline, without connecting to the controller or emitting desktop input.
14. **Axis mapping sandbox** — show raw axis directions and let the user test inversion before saving.
15. **Pointer response preview** — plot the response curve and compare profiles with the same synthetic input.
16. **Motion clutch** — hold-to-enable pointer movement, plus a configurable pause key and emergency release.
17. **Recenter workflow** — explicit recenter action with a countdown and clear indication of whether the controller is still.
18. **Sensitivity by context** — separate desktop, presentation and game profiles with clear active-state labels.
19. **Motion quality score** — explain sample count, variance, gaps and saturation; avoid a misleading single score when data is insufficient.
20. **Pointer latency probe** — estimate software pipeline delay from local timestamps; label it as an estimate, not end-to-end hardware latency.

## Parked: virtual gamepad and games

Existing opt-in implementation is retained for compatibility only. No new gamepad or Steam/SDL work is planned unless explicitly requested.

21. **Opt-in virtual gamepad** — separate uinput device, disabled by default, with explicit create/destroy status.
22. **Stick output modes** — gyro-to-stick, touchpad-to-stick and hybrid; selectable axis and inversion.
23. **Gamepad layout presets** — Xbox-like, generic SDL and custom layout, validated against actual evdev capabilities.
24. **Trigger mapping** — map controller trigger to a digital button first; analog trigger emulation only if input semantics support it.
25. **Steam Input diagnostics** — detect whether Steam sees the virtual device and document duplicate-input avoidance.
26. **SDL test pad** — local test utility showing button and axis values without launching a game.
27. **Per-game profile switcher** — exact executable match, manual override and visible fallback state.
28. **Game session mode** — temporarily suspend desktop mouse output while a virtual gamepad profile is active.
29. **VR runtime bridge research** — isolate OpenXR/OpenVR experiments from the stable daemon; no runtime hooks until the virtual device is reliable.

## Sensor lab and diagnostics

30. **Raw packet inspector** — byte offsets, decoded fields, protocol revision and copyable redacted hex.
31. **Sensor plots** — bounded gyro, accelerometer and magnetometer traces with pause, zoom and axis toggles.
32. **Sensor saturation warnings** — detect repeated extrema and suspicious flat lines without guessing physical units.
33. **Clock diagnostics** — wraparound, backwards timestamps, duplicate samples and long gaps.
34. **Session recorder** — opt-in start/stop, bounded ring buffer, explicit retention and JSON/CSV export.
35. **Calibration history** — keep named local snapshots, compare offsets and restore one with confirmation.
36. **Hardware test checklist** — record controller orientation, OS session type, test result and optional redacted trace.
37. **Diagnostic bundle preview** — show exactly what will be exported before writing the file.
38. **Connection timeline** — scan, connect, service discovery, stream start, stale stream, reconnect and disconnect stages.
39. **Battery trend** — only if the upstream daemon reports verified battery values; never infer a percentage.
40. **Packet-rate and latency panel** — separate BLE packet cadence from desktop UI refresh cadence.

## Desktop experience

41. **Live controller illustration** — restrained original diagram with verified button states; no invented sensor animations.
42. **Searchable action palette** — Ctrl+K to find pages and safe actions.
43. **Tray quick controls** — connect status, pause/resume motion, emergency release and quit; no duplicate daemon owner.
44. **Global hotkeys** — optional, permission-aware, collision detection and visible registration status.
45. **Start minimized / launch at login** — explicit opt-in with a clear disable path.
46. **Reduced-motion mode** — no animated transitions or pulsing status effects.
47. **High-contrast mode** — strong focus indicators, readable labels and keyboard-only navigation.
48. **Theme editor** — custom accent colour while preserving Classic, Purple, Red and Matrix AMOLED presets.
49. **Settings search improvements** — match setting names, descriptions, aliases and current values.
50. **First-run setup check** — verify Python, GTK, BlueZ, uinput permission, daemon owner and optional dependencies.

## Reliability and engineering

51. **Single-owner guard UI** — explain which process owns BLE and why a second daemon will not be started.
52. **Reconnect policy controls** — bounded backoff presets, retry countdown and cancel; daemon remains sole BLE owner.
53. **Service setup wizard** — inspect existing user service, preview changes and require explicit confirmation.
54. **Safe config transactions** — validate full config, back up prior version and restore on failed write.
55. **Profile schema migrations** — versioned import/export with validation and backwards-compatible defaults.
56. **Mock uinput integration tests** — exercise press/release cleanup, disconnect and shutdown without real input devices.
57. **Recorded packet fixtures** — synthetic/redacted test vectors for protocol regression tests.
58. **Wayland/X11 capability report** — explain global-hotkey and cursor-control differences without promising unsupported behaviour.
59. **Release health page** — version, commit, branch, test status and hardware validation status.
60. **Crash-safe logs** — rotation, privacy review and one-click redacted support bundle.

## Build order

- **Next:** finish event timeline and calibration feedback; validate them on the physical controller.
- **Then:** pure gesture recognition and offline replay tests, before connecting gestures to desktop actions.
- **Then:** profile schema/migration and per-app matching research.
- **Then:** offline motion replay, adaptive deadzone visualizer and axis-mapping sandbox.
- **Then:** sensor quality alerts, connection timeline and profile compare/merge.
- **Later:** tray/hotkeys, accessibility improvements and VR runtime research.
- **Parked:** virtual gamepad and Steam/SDL work.

## Recently implemented controller tools

- [x] Hold-to-pause Air Mouse motion clutch with safe gyro re-anchoring.
- [x] Live touchpad observed-range diagnostics and reset.
- [x] Legacy Air Mouse profile migration for new settings.

## Additional controller-focused ideas

61. **Calibration naming** — let users name captures such as "desk", "standing" or "travel" without changing their offsets.
62. **Calibration notes** — attach optional notes about controller orientation and environment to a saved snapshot.
63. **Noise-floor comparison** — compare two stationary captures and show which axes changed most.
64. **Motion replay scrubber** — pause, step and replay a recorded gyro trace at half, normal or double speed.
65. **Synthetic pointer preview** — preview the configured response curve using generated input without moving the real cursor.
66. **Cursor boundary handling** — choose whether large movements stop at screen edges or wrap where the desktop supports it.
67. **Touchpad gesture heatmap** — build a local heatmap from sampled coordinates, with an explicit clear button.
68. **Touchpad edge diagnostics** — report observed min/max coordinates and possible dead strips without recalibrating automatically.
69. **Button reliability report** — count observed press/release transitions and flag unmatched holds in the retained event history.
70. **Input latency breakdown** — separate daemon update interval, UI refresh interval and desktop output timing.
71. **Reconnect explanation** — explain whether reconnect is available, who owns the daemon and why a request may be refused.
72. **Bluetooth adapter inventory** — show adapter presence and powered state using read-only BlueZ information.
73. **Connection quality history** — graph observed disconnects, stream gaps and uptime per app session.
74. **Profile import preview** — list exactly which settings would change before importing a profile.
75. **Profile duplicate tool** — clone a profile with a new name and preserve the original.
76. **Settings change log** — keep a small local list of recent setting edits with restore-one-setting support.
77. **First-run guided tour** — introduce connection, touchpad, Air Mouse, calibration and diagnostics in a short dismissible sequence.
78. **Context-aware help** — explain each control, valid range, restart requirement and whether it affects the daemon or desktop layer.
79. **Safe update checker** — show installed version and release notes without automatically changing files.
80. **Support snapshot redaction preview** — show all fields included in a support bundle and allow users to omit selected sections.

## Non-negotiable rules

- Python Bleak remains the only BLE transport in the stable branch.
- No undocumented BLE writes or firmware commands.
- No second process may own the BLE connection.
- No virtual gamepad device is created unless the user enables it.
- Never claim a saved preference is an active mapping.
- Never claim hardware validation from unit tests.
- Exported diagnostic data must omit Bluetooth addresses and other device identifiers by default.
