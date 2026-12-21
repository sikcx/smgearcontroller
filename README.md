# Gear VR Control Center

The default application is written in Rust. It provides a BlueZ daemon,
Linux uinput mapping, a GTK4 desktop and an optional local web dashboard for
the Samsung Gear VR Controller.

The Python version is preserved on the `python` branch.

## Launch

Install Rust/Cargo, GTK4 and D-Bus development libraries, and BlueZ. The daemon
also needs access to `/dev/uinput`.

```bash
cargo build --release --locked
./desktop.sh
```

Use **Start** in the desktop window. Closing the window leaves the daemon
running. The optional browser dashboard can be launched with `./launch.sh`.

On CachyOS, `bash install-cachyos.sh` builds and installs the binaries and
desktop entry for the current user.

See [Rust setup, migration and testing](docs/RUST.md) for details. The desktop includes gyro clutch, radial actions, gestures, live and per-game
profiles, calibration, replay and optional tray controls. An experimental
[OpenVR driver](docs/RUST.md#steamvr-experimental-driver) provides one
orientation-only controller. Hardware and SteamVR validation remain outstanding.
See the [roadmap](docs/ROADMAP.md) for next steps.
