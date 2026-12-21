# Gear VR Control Center — Rust

Standalone Rust implementation with a BlueZ/BlueR daemon, Linux uinput mapping,
GTK4 desktop, local web dashboard and command-line controls. The Python
application remains available while the Rust version is validated on hardware.

## Build and launch

Linux needs Rust/Cargo, GTK4 development libraries, D-Bus development libraries
and BlueZ. The daemon needs access to `/dev/uinput` and the system Bluetooth
service. Build all binaries together so the control tools can find the daemon.

```bash
cargo build --release --locked
target/release/gearvr-desktop
```

Use **Start** in the desktop window. Closing the window leaves the daemon
running. The sidebar contains touchpad, scrolling, buttons, keyboard actions,
gyro settings, calibration, profiles and live testing. Save settings and restart
the daemon to apply changes. Configure the controller address under Connection
or leave it blank for discovery of a named Gear VR device.

**Session monitor** shows packet rate, interval jitter, maximum gaps, button
states and raw touch/gyro gauges. Timing uses the last 128 notification
intervals. Long gaps exceed twice the median interval. Copy the session
summary for troubleshooting. **Settings backup** exports the current draft
as JSON and validates pasted settings before saving. Reopen the desktop
after restoring a backup.

The optional web interface runs separately

```bash
target/release/gearvr-web
```

Open `http://127.0.0.1:8766`. The web settings editor accepts the same JSON as
the desktop. The Rust web API has its own routes and does not implement every
legacy Python dashboard endpoint.

## Command line and migration

```bash
gearvrctl import-legacy
gearvrctl start
gearvrctl status
gearvrctl stop
gearvrctl profile-save MyProfile
gearvrctl profiles
gearvrctl profile-load MyProfile
```

Use the binaries in `target/release` or install them together on your PATH.
Import reads the legacy input settings, air-mouse settings, keyboard bindings
and calibration. It refuses to overwrite an existing Rust configuration.
Rust settings and profiles live under the XDG config directory in
`gearvr-rust/`. The original files are left untouched. After loading a profile,
reopen the desktop to refresh its controls and restart the daemon to apply it.

The daemon shares the existing instance lock with the Python daemon. Do not run
both implementations simultaneously. The control tools stop only daemons they
started and leave external and systemd processes alone. Logs from managed
starts are in `~/.cache/vrcontroller/rust-daemon.log`.

## Optional desktop integration

Install the binaries into `~/.local/bin` and
`packaging/gearvr-rust.desktop` into `~/.local/share/applications` if desired.
The included user service is intended for an independently supervised daemon.
Install it into `~/.config/systemd/user` and enable it with
`systemctl --user enable --now gearvr-rust.service` only if you want it to
start automatically. Control that service through systemd. No service or
desktop entry is installed by the build.

## Tests and benchmark

```bash
cargo test --locked
cargo clippy --locked --all-targets -- -D warnings
python3 benchmark.py --iterations 50 --repeats 5
```

The benchmark compares the existing Python gyro processor and Rust on identical
synthetic packets. It builds without the desktop feature. Earlier measurements
on the development machine were 13.19 µs/packet and 23.39 MiB peak RSS for
Python, versus 0.23 µs/packet and 3.58 MiB for Rust, with zero output mismatches
over 4,096 packets. These are processor microbenchmarks, not full-app figures.

## Validation limits

The Rust daemon preserves the VR-mode acknowledgement, sensor command and
keepalive sequence. Physical Bluetooth, uinput permissions, gyro orientation,
calibration and desktop behavior still need validation on the target machine.
The Rust app does not yet include the legacy tray integration, full browser
API compatibility, automatic pairing workflow or every legacy dashboard tool.
The Python implementation is preserved on the `python` branch. Validate hardware
before relying on the Rust daemon for regular use.
