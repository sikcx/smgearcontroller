# Gear VR Control Center — CachyOS

A local browser-based desktop control panel for the Samsung Gear VR Controller and the existing `tapiau/Samsung-VR-Controller` Linux daemon.

## What works in this build

- Dark purple responsive GUI with Overview, Bluetooth, Sensor Studio, Input Mapping, Calibration, Air Mouse, Gamepad, SteamVR/OpenXR, Profiles, Appearance, Logs, and Settings pages.
- Starts/stops/restarts/enables/disables the `vrcontroller` systemd **user** service.
- Invokes the upstream `vrcontroller pair` command.
- Scans nearby Bluetooth devices through BlueZ `bluetoothctl`.
- Reads daemon service state and checks its documented live status page at `http://127.0.0.1:8765/`.
- Opens upstream live status page for real button, touchpad, battery and IMU telemetry.
- Persists GUI preferences and named profiles under `~/.config/gearvr-control-center/`.
- Reads and edits `~/.config/vrcontroller/config.toml` without overwriting an existing file.
- Reads the `vrcontroller` user journal via `journalctl`.

## Honest feature boundaries

This is a GUI/control-center around the upstream daemon, not a replacement driver. The upstream README says touchpad/buttons work as mouse and keys, while gyro air-mouse is planned. Virtual gamepad emulation and a SteamVR/OpenVR driver are not provided here. Their pages currently store preferences/layout ideas only and clearly label those features as not implemented. The mapping editor saves Control Center preferences; it does not claim to apply unsupported mapping keys to the daemon. The TOML editor is the direct way to edit the daemon config.

## Install on CachyOS

```bash
unzip gearvr-control-center-cachyos.zip
cd gearvr-control-center
./install-cachyos.sh
```

Or run without installing:

```bash
./launch.sh
```

The app opens `http://127.0.0.1:8766` in your browser. It binds to localhost only and does not expose the control API to your LAN.

## Requirements

- Python 3.10+
- BlueZ (`bluetooth`, `bluetoothctl`)
- Existing upstream `vrcontroller` project/venv or installed user service for controller input
- Existing daemon status page on port 8765 for detailed live telemetry

## Troubleshooting

- `systemctl --user` actions require the upstream user service to be installed.
- Bluetooth scanning requires BlueZ and an active Bluetooth adapter.
- If pairing does not work, first confirm the original daemon works with `.venv/bin/python -m vrcontroller -v` in its own project directory.
- If port 8766 is occupied, edit the bind address/port at the bottom of `app/server.py`.

## Security

The local dashboard binds only to `127.0.0.1`. It does not accept remote connections. Commands are selected from a fixed allow-list and are not executed through a shell.
