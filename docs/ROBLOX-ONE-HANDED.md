# Roblox One-Handed Gear VR Controller Setup

This is a starter mapping for the Samsung Gear VR Controller (ET-YO324) using
GVR Control Deck's current experimental virtual gamepad.

## Current supported mapping

| Gear VR input | Virtual gamepad output |
|---|---|
| Touchpad position | Left stick (movement) |
| Trigger | South / A button |
| Touchpad click | East / B button |
| Home | Start |
| Back | Select |
| Volume up | Right shoulder |
| Volume down | Left shoulder |

The current virtual-gamepad implementation sends touchpad coordinates to the
left stick only. It does **not** currently send gyro motion to the right stick,
and it does not yet provide a per-game Roblox profile loader or editable
button-remapping UI. Do not expect camera control from gyro until that feature
is implemented and tested.

## Enable it

1. Connect the Gear VR Controller in GVR Control Deck.
2. Open **Input Devices → Virtual gamepad**.
3. Press **Enable virtual gamepad**.
4. Leave GVR Control Deck running while playing.
5. Open Steam (if launching Roblox through Steam) and check Steam Input's
   controller test. Roblox support can vary by launch method and game.

## One-handed play notes

- The touchpad is the movement stick.
- Use the trigger for the primary action and touchpad click for the secondary
  action where the game accepts standard gamepad buttons.
- Roblox experiences use different control schemes. Some may require keyboard
  and mouse input or offer in-game control settings.
- If the virtual controller is not listed by Steam, first confirm that Linux
  sees the device and that Steam has been fully restarted after enabling it.

## Known limitations

- Experimental uinput output; Steam/SDL and Roblox acceptance have not been
  validated on every Linux session or Roblox experience.
- No gyro-to-right-stick camera mapping yet.
- No automatic Roblox detection or per-game profile switching yet.
- This preset is a setup guide, not an importable app profile.
