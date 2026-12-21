# Gear VR Control Center — Rust

The Rust application provides a BlueZ daemon, Linux uinput mapping, a GTK4
desktop, a local web dashboard and command-line controls. The daemon runs
independently of the desktop and continues after the window closes.

## Build and launch

Install Rust/Cargo, GTK4 and D-Bus development libraries, and BlueZ. The daemon
needs access to `/dev/uinput` and the system Bluetooth service.

```bash
cargo build --release --locked
./desktop.sh
```

Use **Start** in the desktop window. Configure the controller address under
**Connection**, or leave it blank to discover a named Gear VR controller.
Closing the window leaves the daemon running. Start, Stop and Restart only
manage a daemon started by the control tools. Control systemd services through
systemd. The optional web dashboard runs with `target/release/gearvr-web`
at `http://127.0.0.1:8766`.

On CachyOS, `bash install-cachyos.sh` installs the binaries and desktop entry
for the current user. Keep `gearvr-desktop`, `gearvr-daemon`, `gearvrctl` and
`gearvr-tray` together in the same directory.

## Input features

- **Gyro clutch** reserves a button while enabled. Hold it to aim and release
  it to reposition. Enable the gyro mouse first.
- **Radial menu** defaults to Home. Hold the menu button, touch the pad and
  swipe toward one of eight directions. Release the button to run the action.
  Return to the starting point to cancel. Actions accept key codes joined by
  `+`, or `none`. Disconnecting cancels the selection.
- **Gestures** reserve a separate button. Hold it while swiping, double-tapping,
  tilting or shaking. Configure each action in the desktop. Tilt and shake
  thresholds are provisional and need controller testing.
- **Profiles** save named layouts. Switch using the desktop buttons or
  `gearvrctl profile-load NAME`. Input settings apply live at the next packet;
  changing the controller address requires a daemon restart.
- **Per-game profiles** match exact Linux process names from `/proc/*/comm`
  (up to 15 bytes). Rules are checked every two seconds while connected.
  The saved base layout returns when the game exits. If several rules match,
  the first process name in alphabetical order wins.

Choose distinct buttons for clutch, radial menu, gestures and scrolling.
Reserved buttons do not also send their normal action. Settings and profiles
are stored in `$XDG_CONFIG_HOME/gearvr-rust/`, normally
`~/.config/gearvr-rust/`.

## Motion, calibration and replay

**Live telemetry** shows a projected 3D controller and available battery
percentage. The desktop sends a low-battery notification at 15% or below
when the controller reports a battery level. Recenter resets the orientation
reference. The orientation filter integrates all samples and uses gravity
to correct pitch and roll when acceleration is near 1 g. Yaw can drift.
The sensor-to-display axis mapping and scale need physical validation.

Use **Calibration wizard** to capture stationary gyro bias, then configure
axes and tune sensitivity and smoothing. Save settings to apply them.
**Session monitor** shows packet timing and raw input activity.
**Telemetry recorder** retains up to 600 packets. Stop recording and choose
**Replay into simulated input** to run the saved layout through an in-memory
sink. Replay reports event count and pointer displacement without injecting
desktop input. Export JSON to retain a capture.

**System tray** starts a separate StatusNotifier process with Open, Start,
Stop, Restart and Quit controls. It stays active until Quit tray is selected.
A compatible desktop tray host is required. Desktop notifications require a
notification service.

## SteamVR experimental driver

The optional OpenVR server driver exposes one right-hand controller with
orientation, trigger, grip, menu, trackpad and two extra buttons. Position is
simulated with a head-relative offset when a raw HMD pose is available.
There is no measured positional tracking. Raw spaces may differ between
drivers, so the offset and axis mapping require headset validation.

Build with a C++ compiler and `ar` installed.
The OpenVR driver header is included under `vendor/openvr` with Valve's
license. It comes from the [OpenVR SDK](https://github.com/ValveSoftware/openvr)
and has normalized trailing whitespace.

```bash
bash tools/build-openvr.sh
```

The script prepares `target/openvr/gearvr` (or the equivalent under
`CARGO_TARGET_DIR`). Register that directory with SteamVR's `vrpathreg
adddriver` tool, then restart SteamVR. Use `vrpathreg removedriver` with the
same directory to unregister it. See Valve's
[OpenVR driver documentation](https://github.com/ValveSoftware/openvr/blob/master/docs/Driver_API_Documentation.md)
for the runtime tools and driver management. Enable **Send input to SteamVR**
on the SteamVR page while the daemon is connected. This releases and pauses
desktop input until VR mode is disabled. The driver consumes local telemetry
and never opens a Bluetooth connection itself.

The configured recenter button resets the reference. An optional held layer
remaps physical buttons to VR actions. Configure bindings in SteamVR for each
application. Some games require two controllers or positional tracking and
may not work with this device. SteamVR loading, bindings, tracking alignment
and game compatibility have not been validated on a headset.

## Command line and integration

```bash
gearvrctl import-legacy
gearvrctl start
gearvrctl status
gearvrctl stop
gearvrctl profile-save MyProfile
gearvrctl profiles
gearvrctl profile-load MyProfile
```

Import reads legacy settings and refuses to overwrite an existing Rust config.
The daemon shares the instance lock with the Python daemon. Managed start logs
are in `~/.cache/vrcontroller/rust-daemon.log`. An optional user service in
`packaging/gearvr-rust.service` can be installed and controlled through systemd.
No service is installed automatically.

## Tests and benchmark

```bash
cargo test --locked
cargo clippy --locked --all-targets --all-features -- -D warnings
bash tools/build-openvr.sh
python3 benchmark.py --iterations 50 --repeats 5
```

The benchmark compares the Python and Rust gyro processors on synthetic
packets. Earlier development-machine measurements were 13.19 µs/packet and
23.39 MiB peak RSS for Python, versus 0.23 µs/packet and 3.58 MiB for Rust.
These are processor microbenchmarks, not full application measurements.

## Validation limits

Physical Bluetooth, uinput permissions, gesture thresholds, battery reporting,
orientation alignment and SteamVR behavior require hardware validation.
The web interface does not implement every legacy Python API.
