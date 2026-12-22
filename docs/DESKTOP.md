# Native desktop control center

Run `./desktop.sh` from the project, or use `gearvr-desktop` after the CachyOS
installer. The browser fallback remains available through `./launch.sh`.
The desktop launcher uses system Python for PyGObject and GTK4. The daemon
uses the project virtual environment when present, otherwise the Python
interpreter that launched the control helper. Install the daemon dependencies
from `requirements.txt` in that environment.

## Architecture and lifecycle

- GTK4/PyGObject uses the system GTK libraries and an event-driven main loop.
  It requires no bundled browser or JavaScript runtime. The window receives
  a compact local status stream, coalesced to at most five updates per second.
  Unchanged values do not redraw the telemetry label.
- The desktop and browser interfaces share a process controller. Explicit Start
  launches the bundled daemon in its own session with detached standard input
  and log output. A cross-process lock serializes controls. The daemon's own
  instance lock provides a second guard against duplicate connections.
- The controller records the PID and Linux process start time for processes it
  launches. It never adopts an external daemon or named systemd user service.
  Stop and Restart refuse to stop those processes. Use their original owner
  to control them.
- Closing or crashing either UI leaves the daemon running. The bundled daemon
  also handles optional gyro and keyboard output, so these continue without a
  UI. Disconnect and shutdown release the virtual inputs. The interfaces never
  restart the daemon in response to a status failure. They reconnect to the
  status stream with bounded backoff and report unexpected exits. Start again
  explicitly if the daemon exits.
- The daemon log and managed-process record are under
  `~/.cache/vrcontroller/`. Settings use the existing dashboard JSON and daemon
  TOML files. Restart the daemon after changing touchpad or button settings.
  Gyro settings are applied while running. The Air Mouse sensitivity page also shows live raw X/Y/Z gyro meters and motion magnitude; the touchpad page shows the live raw coordinate position and recent movement trail. Touchpad pointer presets and reset controls write the daemon TOML settings, so restart the daemon after using them. Scroll presets write only the scroll speed setting.
- On desktops providing a StatusNotifierWatcher, a tray icon can reactivate
  the open window. Closing the window exits the UI and removes its tray icon.
  The daemon remains independent. Tray display depends on the desktop shell.

Older external daemons can expose the original event stream to the desktop
window. Persistent gyro/keyboard output without a browser requires the updated
bundled daemon. The desktop UI does not take over an older external daemon.

## Calibration

Enable the gyro mouse under **Air mouse → Sensitivity**. Place the controller
still on a stable surface and select Calibrate gyro under **Axes & calibration**.
The capture checks raw sample
stability before saving median offsets. Adjust sensitivity, smoothing,
deadzone and raw axes to suit your grip. The nominal sensor scale and axis
signs still need physical verification.

## Testing features

Use the sidebar to browse categories and subcategories, or press **Ctrl+K**
to search settings. Search also matches terms such as deadzone, invert and
scroll modifier.

Open **Diagnostics → Live input test** with the bundled daemon running and the controller
connected. Select **Start live test**, press and release each of the six
buttons, slowly swipe across the touchpad, and rotate the controller. The
scope shows raw touch and gyro values. Checks pass after observing at least
10 packets and 30 samples, all six button presses, 10 touch movements spanning
50 raw counts, and gyro variation of 25 raw counts on any axis. The test
finishes automatically when all checks pass. You can stop early and copy the
JSON report. A disconnect interrupts the test; start a new one after reconnecting.

Live tests observe existing telemetry. Enabled input mappings still operate
normally while you test. **Run offline self-tests** checks gyro math and
configuration validation using synthetic data without accessing hardware or
emitting input. Older external daemons without diagnostic counters cannot
run live checks.

## Idle measurements

The following measurements were taken on the development Linux desktop with
no controller daemon started by the benchmark. Each measurement followed a
three-second warm-up and sampled five seconds of idle time.

| Interface | Processes | Summed RSS | CPU, one core |
|---|---:|---:|---:|
| GTK4 window | 1 | 156.7 MiB | 0.95% |
| Browser dashboard and headless Chromium | 14 | 1095.3 MiB | 5.40% |

RSS sums can double-count shared pages. The browser was headless with GPU
rendering disabled, so this does not measure a visible browser window or
active gameplay. The shared daemon is excluded. Results vary by desktop and
browser version.

Reproduce with

```bash
/usr/bin/python3 tools/benchmark_desktop.py --seconds 5
```

This opens a brief GTK window and launches an isolated headless browser and
dashboard using temporary settings. It does not start or stop a controller
daemon. A graphical session and a browser executable are required.

## Tests

The standard suites cover detached process lifecycle, duplicate starts,
external ownership, crash detection and settings. The opt-in GTK test opens
and closes windows with a mocked client

```bash
GEARVR_TEST_GTK=1 /usr/bin/python3 -m unittest discover -s tests -p test_gtk_desktop.py -v
```

The tray integration test uses a private D-Bus session with a simulated
watcher

```bash
GEARVR_TEST_DBUS=1 /usr/bin/python3 -m unittest discover -s tests -p test_tray.py -v
```

Live controller input and tray behavior should also be verified on the target
desktop.


## Session monitor export

Open **Controller → Session monitor** while telemetry is flowing. The monitor keeps the latest 600 status samples in memory and provides **Copy session JSON** and **Copy session CSV** actions. Paste the clipboard contents into a file or diagnostic issue. JSON includes the observed update count, the number of older samples no longer retained, and button press-edge totals. CSV provides timestamp, state, packet rate, buttons, touch coordinates and raw gyro/accelerometer axes. Bluetooth addresses are excluded. This is a sampled status-stream capture, not a lossless BLE packet recorder; sensor units and axes may be unverified.


## Session report analysis

The JSON session export includes a summary calculated from the retained desktop status samples:

- Gyroscope and accelerometer X/Y/Z sample counts, minimum, maximum, mean and population standard deviation.
- Sampled update duration and mean/maximum interval between desktop status updates.
- The existing button-edge totals and observed/retained sample counts.

These are descriptive raw-count statistics. Intervals measure the coalesced desktop status stream, not individual BLE packet timing; a long interval is not proof of packet loss. Sensor units and axis orientation remain unverified.

The JSON summary also reconstructs observed button press/release edges from the retained status samples. These are only transitions visible in the coalesced stream; very short presses can be absent and the list is not a lossless hardware event log.


## Experimental feature suite (0.5.0)

The native desktop app now includes a controller diagram, an opt-in virtual gamepad, gesture binding editor, per-application Air Mouse profiles, Steam/SDL capability checks, Bluetooth recovery request and complete backup/restore.

- The virtual gamepad is created only after pressing **Enable virtual gamepad**. It maps controller buttons to standard gamepad buttons and touchpad position to the left stick. It is closed on disable or app exit. It is an experimental uinput device; Steam/SDL recognition and physical touchpad range still require testing.
- Gesture bindings are saved locally but not executed yet. Live execution is gated until raw touch contact down/up and coordinate semantics are verified.
- Per-application Air Mouse switching uses `xdotool` on X11. Wayland does not expose an equivalent app identity through this feature, so automatic switching is unavailable there.
- Bluetooth recovery restarts through the current daemon owner. It does not create a second BLE connection or take over an externally owned service.
- Backup/restore uses the local dashboard API on `127.0.0.1:8766` and includes daemon configuration, settings, calibration, named Air Mouse profiles and experimental feature state.
