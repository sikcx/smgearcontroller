# Gear VR Control Center roadmap

## Available

- Hold-to-aim gyro clutch and eight-direction radial actions.
- Button-gated swipe, double-tap, tilt and shake gestures.
- Live profile switching and process-based game profiles.
- Orientation visualizer, recentering, battery display and low-battery notices.
- Guided calibration, simulated recording replay and optional StatusNotifier tray.
- Experimental OpenVR driver for one orientation-only controller with a
  configurable action layer. Desktop input pauses in VR mode.

## Next

1. Validate sensor axes, timing, gesture thresholds and bias on an SM-R324.
2. Test the OpenVR driver in SteamVR with a headset, including bindings,
   simulated arm placement, recentering and disconnect recovery.
3. Collect game compatibility reports and add tested application bindings.
4. Add a compositor-compatible system-wide radial overlay.
5. Expand automated UI and process-supervision tests and measure full-app
   idle resource use and latency.

Some VR applications require two controllers or measured positional tracking.
