# Gear VR Control Center roadmap

## Available now

- One-controller mouse, presentation and media layouts can be saved as
  profiles from the desktop. Load a profile and restart the daemon to apply it.
- The SteamVR page opens SteamVR through the Steam URI handler.
- The session monitor reports notification timing and raw input activity.

## Next · Reliable single-controller use

- Validate all layouts with an SM-R324 on Linux and collect timing traces.
- Add a configurable hold-to-clutch action for gyro movement, with a clear
  indicator and release on disconnect.
- Add a quick profile selector that applies changes without reopening the UI.
- Add recorded-session replay into a simulated input sink for regression tests.

## Research · SteamVR

The launcher does not register a tracked controller. A native integration
requires an OpenVR driver and input bindings. Valve documents the driver
interfaces in the [OpenVR Driver API](https://github.com/ValveSoftware/openvr/blob/master/docs/Driver_API_Documentation.md).

1. Verify gyro units, axis orientation, timestamp behavior and drift on hardware.
2. Prototype a single virtual controller with orientation-only tracking.
   Report position as unavailable or explicitly simulated. An IMU alone cannot
   provide reliable room-scale position.
3. Define trigger, touchpad, click, menu and grip actions and test bindings in
   SteamVR. Keep desktop output disabled while the driver owns input.
4. Add driver discovery, install and uninstall instructions, then test startup,
   disconnects and shutdown with a real SteamVR installation.
5. Evaluate per-application one-handed bindings. Some VR applications require
   two tracked controllers or positional tracking and may remain incompatible.

## Later

- Add a tray indicator where the desktop supports StatusNotifier.
- Expand automated tests for UI navigation, process supervision and simulated
  BLE stream interruptions.
- Compare full-app idle CPU, memory and input latency with the Python branch.
