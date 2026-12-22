# Gear VR Control Center — CachyOS

**Application version: 0.7.0** (development branch: `gui-redesign`)

A native GTK4 control center, optional browser dashboard and BLE/uinput daemon
for the Samsung Gear VR Controller **ET-YO324 / SM-R324** on Linux. The daemon
is bundled under `daemon/vrcontroller` and is based on
[tapiau/Samsung-VR-Controller](https://github.com/tapiau/Samsung-VR-Controller)
under its MIT license. See `daemon/LICENSE`.

## Feature status

| Feature | Status |
|---|---|
| Dashboard and daemon communication | Verified working |
| BLE controller connection | Verified working |
| Touchpad desktop cursor | Verified working |
| Physical buttons | Supported |
| ET-YO324 live telemetry and sensor values | Needs validation |
| Gyro air mouse | Timestamped rate processing implemented; physical tuning still needs validation |
| Standalone BLE driver | Not implemented |
| Virtual gamepad | Experimental opt-in feature retained for compatibility; parked and not a development priority |
| VR runtime bridge | Not implemented |

The bundled daemon uses Bleak for BLE transport. The standalone driver entry
above refers to a separate driver implementation.

## Current interface

The dashboard includes:

- Overview with daemon/service state and quick controls.
- Bluetooth device scan through BlueZ.
- Sensor-status page linking to the upstream live telemetry page.
- Upstream default input reference and a direct TOML config editor.
- Interactive raw-sensor baseline capture with saved reference offsets.
- Gyro air-mouse output through Linux uinput, with sensitivity, smoothing, motion deadzone, axis inversion and a stationary gyro-bias calibration action.
- Opt-in virtual uinput gamepad with physical button remapping, Xbox-style/Nintendo-style/trigger-only presets, touchpad-to-left-stick deadzone/sensitivity/response-curve controls, X/Y inversion, live mapped-input readout and per-application gamepad profiles on supported X11 sessions. The device is not created until explicitly enabled.
- Editable dashboard mapping profiles stored locally; applying them to the upstream daemon is not yet wired.
- System diagnostics for Python, Bleak, Bluetooth CLI, `/dev/uinput` availability and daemon reachability.
- Read-only 30-point controller health report covering connection/stream quality, touchpad/button input, sensor telemetry, and calibration age/quality.
- Bounded in-memory telemetry history (up to 600 packets), packet-rate/uptime statistics, a live gyro trend chart and button-transition timeline.
- Native session monitor with bounded capture and clipboard export to JSON or CSV; JSON includes per-axis raw sensor statistics, sampled update timing summaries, observed button press/release edges and data-quality checks for invalid, duplicate or out-of-order timestamps and long desktop-update pauses; exports omit Bluetooth addresses.
- Desktop connection-session tracking with live connection uptime, observed disconnect counts, last connection event/reason and a reset control; stream errors end the active session and are shown as offline events.
- Air Mouse live X/Y/Z gyro meters, current motion magnitude, reset-to-default controls and the existing independent sensitivity/axis presets.
- Touchpad live coordinate visualizer with a short movement trail, pointer-feel presets, one-click defaults reset, and slow/normal/fast scrolling presets.
- Browser-side JSON/CSV telemetry capture export for protocol debugging.
- Live raw touchpad-byte position preview, BLE session uptime and packet throughput.
- Full JSON backup/restore for dashboard settings, profiles, calibration references and daemon TOML config.
- Saved preference profiles and service journal logs.
- Responsive dark-violet interface designed for desktop and mobile-sized windows.

## What currently works

- Start, stop and restart locally managed daemons. Existing daemons and
  systemd user services remain under their original owner's control.
- Invoke the bundled `vrcontroller pair` command.
- Scan nearby BLE devices with Bleak, show RSSI/service UUID metadata, and flag likely ET-YO324 matches using its documented service UUID/name hints.
- Explicitly connect to a selected BLE device, subscribe to the documented data characteristic, and display decoded notification snapshots through a local API. This is passive: the app sends no GATT writes or stream-start commands.
- Fall back to `bluetoothctl` scanning when the Bleak backend is unavailable.
- Check whether the upstream status page responds at `http://127.0.0.1:8765/`.
- View recent `vrcontroller` journal entries.
- Read and edit `~/.config/vrcontroller/config.toml`.
- Save dashboard preferences and named profile snapshots under `~/.config/gearvr-control-center/`.
- Local-only HTTP API with a fixed command allow-list, no wildcard CORS, and bounded JSON request bodies.
- Provisional pure-Python decoder for the documented 60-byte ET-YO324 notification layout, with synthetic unit tests.

## Important limitations

- The direct BLE connection/notification path is newly implemented but has not been tested on the physical controller. Some firmware may require an acknowledgement-aware stream-start sequence; this build deliberately does not send it.
- The 60-byte decoder is provisional and has not been checked against real controller captures.
- Structured raw notification fields are shown when packets arrive; physical sensor units and touchpad coordinate packing remain unverified.
- Calibration stores averaged raw accelerometer/gyroscope reference offsets; it does not alter the upstream daemon's sensor stream.
- The bundled daemon emits optional gyro and keyboard output through Linux
  uinput, even when both interfaces are closed. The gamepad page stores
  preferences without creating a virtual gamepad.
- Gyro pointer output is an early hardware-dependent implementation; raw sensor scale and axis orientation still need physical tuning. Steam/SDL acceptance and physical button/axis orientation still require hardware testing. Relative touchpad mode, chord actions and SteamVR/OpenXR integration remain unimplemented.
- Telemetry history is memory-only and resets when the BLE session reconnects or the dashboard process restarts.
- Controller connection and touchpad cursor movement have been verified. Sensor scales, timestamp semantics and touchpad coordinate packing still need validation.
- The connection status is only a hint derived from the daemon's status page; it is not a direct BLE connection-state API.

See the [full feature programme](docs/FULL-FEATURE-PROGRAMME.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md) for the milestone checklist and [ET-YO324 protocol notes](docs/ET-YO324-PROTOCOL-NOTES.md) for research references and a safe implementation plan.

## Install on CachyOS

Requirements: Python 3.11+, GTK4, PyGObject, system Python evdev, BlueZ
(`bluetoothctl`), and the dependencies in `requirements.txt`. A systemd
user service is optional.

The installer creates an isolated virtual environment under `~/.local/share/gearvr-control-center/.venv`; it does not install Python packages into the system interpreter.

```bash
unzip gearvr-control-center-cachyos.zip
cd gearvr-control-center
./install-cachyos.sh
```

Run the native window from the project directory

```bash
./desktop.sh
```

The installer also adds a **Gear VR Control Center** desktop entry and
`gearvr-desktop` launcher. `desktop.sh` uses `/usr/bin/python3` for the
system GTK bindings. Set `GEARVR_GTK_PYTHON` to another interpreter with
PyGObject, GTK4 and evdev if needed.

The browser dashboard remains available as a fallback

```bash
./launch.sh
```

The browser dashboard opens at `http://127.0.0.1:8766`; the daemon status
endpoint is at `http://127.0.0.1:8765`. Both interfaces use explicit Start,
Stop and Restart controls. Closing either interface leaves the daemon and
its virtual inputs running. Reopening reconnects to the existing daemon.
Unexpected exits are reported and can be started again explicitly.
Externally started daemons and named systemd services remain under their
original owner's control. See [desktop architecture and measurements](docs/DESKTOP.md).

The desktop sidebar includes searchable settings and **Diagnostics** pages
with live input checks, raw sensor readouts, offline self-tests and a
copyable test report.

## Customising input

- **Input mappings** contains daemon touchpad sensitivity, cursor acceleration,
  smoothing, X/Y inversion, scrolling, button actions and feature toggles.
  Use evdev names such as `BTN_LEFT`, `KEY_ENTER` or
  `KEY_LEFTCTRL+KEY_C`. Use `none` to disable a button action.
- **Air mouse** contains the separate gyro enable switch, sensitivity,
  per-axis gain, axis selection, inversion, smoothing, deadzone, response
  curve and speed limit. Keep the controller still during calibration.
- **Input mappings** also contains the optional virtual keyboard controls.
  Dashboard keyboard and gyro output are disabled by default.

Daemon input settings are saved to `$XDG_CONFIG_HOME/vrcontroller/config.toml`
or `~/.config/vrcontroller/config.toml` when XDG_CONFIG_HOME is unset.
Restart the daemon to apply them. Restart externally managed services through
their owner. Dashboard air-mouse and keyboard settings are saved separately
under `~/.config/gearvr-control-center/` and apply to the dashboard's virtual
outputs. The TOML editor remains available for direct configuration.

### Gyro calibration and tuning

Enable **Air mouse** only when a second virtual pointer is wanted. The dashboard
needs access to `/dev/uinput`. Touchpad and button handling in the daemon remain
independent of gyro motion.

Place the controller motionless on a stable surface and select **Calibrate
gyro**. The five-second capture rejects insufficient samples, large resting
rates and excessive variation. The saved median gyro offsets are subtracted
from subsequent readings. Recalibrate if resting drift changes. These checks
are conservative raw-count heuristics and cannot detect every slow movement.

Start with the default sensitivity and linear response. Increase master or
per-axis sensitivity for more movement, lower smoothing for faster response,
and increase the raw-count deadzone if the pointer drifts. A response curve
above 1 reduces low-rate motion. The speed limit caps combined pointer speed.
Select the raw axis for each screen direction and use the inversion switches
if the direction is reversed. Rotate one direction at a time while watching
the raw channels to identify the appropriate axes.

The controller frame is described as X right, Y forward and Z out of the
touchpad face by the [gearvr-controller documentation](https://docs.rs/gearvr-controller/latest/gearvr_controller/#axes).
Its [published nominal gyro scale](https://docs.rs/gearvr-controller/0.1.2/gearvr_controller/protocol/constant.GYRO_SCALE.html)
is approximately 0.001222 rad/s per count. This project uses that nominal
scale and a configurable pointer gain. The actual scale, signs and comfortable
axis mapping on your controller still need physical verification.

Motion is integrated using each sample's wrapping controller timestamp,
nominally 1 MHz. The local status stream delivers intermediate samples as well
as the latest packet. Duplicate and out-of-order samples are ignored, and
gaps over 12 ms or extreme rates reset the filter instead of replaying a
jump. A stalled status client skips old packets. Disconnect and shutdown
clear gyro state and release virtual inputs.

Touchpad scrolling uses the configured modifier while sliding. Disabling
button actions still allows the modifier to activate scrolling. Disabling
the touchpad also disables scrolling.

## Tests

Run the offline smoke tests with:

```bash
python -m unittest discover -s tests -v
PYTHONPATH=daemon python -m pytest daemon/tests -q
```

Install the runtime requirements and `pytest` in your virtual environment to run both suites. GitHub Actions runs both suites on pushes and pull requests to `main`.

## Troubleshooting

- Check the overview for ownership, supervision state, retry count and the last error. Stop or restart an external service through its original owner.
- Bluetooth scanning requires BlueZ and an active Bluetooth adapter.
- If pairing fails, first verify the upstream project independently with `.venv/bin/python -m vrcontroller -v` from its own directory.
- Only one application can hold the controller's BLE connection at a time.
- If port 8766 is occupied, change the bind port in `app/server.py`.

## Bundled daemon and upstream credit

- `daemon/vrcontroller/` contains the daemon and Linux uinput integration.
- Original project: [tapiau/Samsung-VR-Controller](https://github.com/tapiau/Samsung-VR-Controller), distributed under MIT; upstream license is preserved in `daemon/LICENSE`.

- [ET-YO324 protocol notes](https://github.com/tapiau/Samsung-VR-Controller/blob/master/doc/protocol.md)
- [Additional protocol research](https://github.com/dennisonbertram/gearvr-controller/blob/main/PROTOCOL.md)
- [Rust decoder/transport project](https://github.com/bagobor/gearvr-controller)

## Security

The dashboard binds to `127.0.0.1`. Commands are selected from a fixed allow-list and are not executed through a shell. Do not expose this control interface to an untrusted network.

Not affiliated with Samsung.


## Calibration history and setup readiness

The native Calibration guide retains the 10 most recent successful calibration captures.
You can inspect their gyro/accelerometer raw offsets and stationary-sample spread,
then explicitly restore a previous capture. History is stored locally in
`~/.config/gearvr-control-center/calibration-history.json`.

Diagnostics also includes a non-invasive first-run setup check for Python,
Bleak, optional evdev output support, BlueZ/D-Bus, desktop session and the
currently observed daemon state. It does not install packages, start services
or open another Bluetooth connection.

Virtual gamepad development is parked. Its existing opt-in implementation is
left in place for compatibility; current work is focused on the physical
controller, Air Mouse, touchpad, calibration and diagnostics.


## Air Mouse motion clutch and touchpad range diagnostics

Air Mouse settings now include an optional hold-to-pause motion clutch. Choose a
physical controller button; while held, pointer movement pauses and the gyro
integration timeline resets so releasing the clutch does not cause a cursor jump.
The button's normal mapping remains unchanged.

The Touchpad page also tracks observed coordinate minima/maxima and range coverage
for the current preview session. These are desktop UI status samples, not a raw
BLE packet count or a claim about the controller's full physical sensor range.


## Controller health assessment (v0.7.0)

The native Diagnostics page can build a read-only health assessment from telemetry
already observed by the app. It highlights connection state, stream freshness,
low reported battery, available sensor vectors and saved calibration, then
includes the underlying 30-point report. Use **Copy report** to share the complete
text with a support request. Missing telemetry is labelled as limited information,
not automatically diagnosed as broken hardware. The report does not open a BLE
connection, send controller input or include the Bluetooth address.


## Battery history and drain estimate (v0.8.0)

The native Session monitor now tracks reported battery percentage changes in a
bounded in-memory history. It displays the observed minimum/maximum and net
change. A rough percentage-per-hour trend appears only after at least five
minutes between changed readings; unchanged, missing, invalid or out-of-order
samples are not used to invent a rate. This is an estimate from the controller's
reported integer percentage, not a battery-health test or runtime prediction.
Resetting the session capture also clears this history.
