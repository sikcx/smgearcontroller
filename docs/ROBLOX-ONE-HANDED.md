# Roblox One-Handed Gear VR Controller Setup

GVR Control Deck includes a one-handed virtual gamepad layout for the Samsung
Gear VR Controller (ET-YO324).

## Mapping

| Gear VR input | Virtual gamepad output |
|---|---|
| Touchpad position | Left stick — character movement |
| Gyroscope Z rotation | Right stick X — camera left/right |
| Gyroscope X rotation | Right stick Y — camera up/down |
| Trigger | South / A |
| Touchpad click | East / B |
| Home | Start |
| Back | Select |
| Volume up/down | Right/left shoulder |

Gyroscope output uses raw controller counts with a noise deadzone and bounded
response. Axis direction and sensitivity may need physical tuning; it is not
claimed to be calibrated for every controller.

## Enable

1. Connect the Gear VR Controller in GVR Control Deck.
2. Open **Input Devices → Virtual gamepad**.
3. Press **Enable Roblox one-handed gamepad**.
4. Keep GVR Control Deck running while playing.
5. Confirm the virtual device appears in Linux/Steam before launching Roblox.

Roblox experiences have different input support. Some may require keyboard
and mouse controls or have their own controller settings. This sends standard
Linux gamepad events; it cannot guarantee every Roblox experience accepts them.

## Troubleshooting

If the gamepad does not appear, check /dev/uinput access and confirm Linux
lists **GVR Control Deck Virtual Gamepad** in /proc/bus/input/devices.
Restart Steam after enabling if Steam was already open.
