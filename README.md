# Gear VR Control Center — CachyOS

A local-only control panel and BLE/uinput daemon for the Samsung Gear VR Controller **ET-YO324 / SM-R324** on Linux. The daemon is bundled under `daemon/vrcontroller`, so the dashboard and controller driver are maintained and pulled from this single repository. The bundled daemon is based on [tapiau/Samsung-VR-Controller](https://github.com/tapiau/Samsung-VR-Controller) under its MIT license; see `daemon/LICENSE`.

## Current interface

The dashboard includes:

- Overview with daemon/service state and quick controls.
- Bluetooth device scan through BlueZ.
- Sensor-status page linking to the upstream live telemetry page.
- Upstream default input reference and a direct TOML config editor.
- Interactive raw-sensor baseline capture with saved reference offsets.
- Gyro air-mouse output through Linux uinput, with sensitivity, smoothing, motion deadzone, axis inversion and a stationary gyro-bias calibration action.
- Physical button-state monitor and gamepad layout/deadzone preference tester (no virtual uinput device is created).
- Editable dashboard mapping profiles stored locally; applying them to the upstream daemon is not yet wired.
- System diagnostics for Python, Bleak, Bluetooth CLI, `/dev/uinput` availability and daemon reachability.
- Bounded in-memory telemetry history (up to 600 packets), packet-rate/uptime statistics, a live gyro trend chart and button-transition timeline.
- Browser-side JSON/CSV telemetry capture export for protocol debugging.
- Live raw touchpad-byte position preview, BLE session uptime and packet throughput.
- Full JSON backup/restore for dashboard settings, profiles, calibration references and daemon TOML config.
- Saved preference profiles and service journal logs.
- Responsive dark-violet interface designed for desktop and mobile-sized windows.

## What currently works

- Start and stop dashboard-owned daemons. Existing daemons and systemd user services remain under their original owner's control. Enable/disable autostart requires an installed user service.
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
- The optional gyro air mouse emits relative pointer events through Linux uinput. It uses raw gyro samples with configurable tuning and calibration offsets. The gamepad page monitors button states and stores preferences without creating a virtual gamepad.
- Gyro pointer output is an early hardware-dependent implementation; raw sensor scale and axis orientation still need physical tuning. Virtual gamepad, live mapping application and SteamVR/OpenXR integration are not implemented.
- Telemetry history is memory-only and resets when the BLE session reconnects or the dashboard process restarts.
- No physical-controller end-to-end test has been completed for this repository. Sensor scales, timestamp semantics and touchpad coordinate packing remain unverified.
- The connection status is only a hint derived from the daemon's status page; it is not a direct BLE connection-state API.

See the [full feature programme](docs/FULL-FEATURE-PROGRAMME.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md) for the milestone checklist and [ET-YO324 protocol notes](docs/ET-YO324-PROTOCOL-NOTES.md) for research references and a safe implementation plan.

## Install on CachyOS

Requirements: Python 3.11+, BlueZ (`bluetoothctl`), and the dependencies in `requirements.txt`. The BLE daemon is included; a separate checkout is not required. A systemd user service is optional.

The installer creates an isolated virtual environment under `~/.local/share/gearvr-control-center/.venv`; it does not install Python packages into the system interpreter.

```bash
unzip gearvr-control-center-cachyos.zip
cd gearvr-control-center
./install-cachyos.sh
```

Or run from the project directory:

```bash
./launch.sh
```

The dashboard opens at `http://127.0.0.1:8766`; the daemon status endpoint is at `http://127.0.0.1:8765`. The dashboard starts a supervised daemon when none is already running. A user systemd manager is used for a uniquely named transient service when available. Otherwise the dashboard uses a local supervisor. Closing the dashboard stops its own daemon and releases its virtual inputs. An existing external daemon or named service stays running and must be controlled by its owner.

The dashboard stays available after a daemon crash. It retries dashboard-owned processes up to three times with increasing delays, then reports failure in the overview. Use Start daemon to retry manually. External status failures are reported without restarting or stopping the external process. The dashboard binds to localhost only.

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
