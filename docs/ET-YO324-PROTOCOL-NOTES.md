# ET-YO324 protocol implementation notes

This is a short engineering note for future Linux integration work. It is a summary of public reverse-engineering references, **not a claim that this repository has tested the protocol on hardware**.

## Known BLE layout

The controller is a Bluetooth Low Energy device. Public implementations identify the vendor service as:

- Service: `4f63756c-7573-2054-6872-65656d6f7465`
- Data characteristic: `c8c51726-81bc-483b-a052-f7a14ea3d281` (read/notify)
- Command characteristic: `c8c51726-81bc-483b-a052-f7a14ea3d282` (read/write)
- Standard battery characteristic: `00002a19-0000-1000-8000-00805f9b34fb` (0x2A19)

The data stream is documented as 60-byte little-endian notifications. The packet contains three 16-byte IMU samples, followed by magnetometer, touchpad, button, temperature and status/battery bytes.

## Packet fields (public references)

| Offset | Field |
|---:|---|
| 0, 16, 32 | Three sample timestamps and accelerometer/gyroscope triplets |
| 48–53 | Magnetometer X/Y/Z |
| 54–56 | Touchpad state and packed X/Y coordinates |
| 57 | Temperature in the newer protocol notes |
| 58 | Button bit field |
| 59 | Battery percentage in the newer protocol notes |

The commonly documented button masks are trigger `0x01`, Home `0x02`, Back `0x04`, touchpad click `0x08`, volume up `0x10`, and volume down `0x20`. Treat these as protocol-reference data until validated with packet fixtures and a real ET-YO324.

## Streaming handshake

The newer hardware notes describe an ordering-sensitive start sequence: send `08 00`, wait for the matching two-byte notification acknowledgement, then send `01 00`. Sending the commands back-to-back can stop the high-rate stream on some observed firmware. A keep-alive command is documented as `04 00`.

Do not send undocumented commands. In particular, avoid the controller's firmware-update service and experimental calibration commands.

## Decoder status in this repository

A provisional pure-Python decoder now lives in `app/protocol.py`. It validates the 60-byte length, unpacks three raw IMU samples and raw magnetometer values, preserves touchpad bytes, decodes the documented button mask, and only reports battery percentage when the raw value is in the 0–100 range. It intentionally does not apply physical units, infer touchpad coordinate scaling, or claim that the field layout is confirmed for every firmware revision. Synthetic tests are in `tests/test_protocol.py`; these validate parser behaviour, not the controller protocol itself.

## Implementation plan

1. Add a transport abstraction (BlueZ/BLE) that can be tested independently of the UI.
2. Add a pure packet decoder with recorded fixtures and bounds/length checks.
3. Expose decoded telemetry through a localhost-only API.
4. Add a simulated packet source so the UI can be developed without hardware.
5. Only after parser tests pass, validate connection, reconnect and sensor output on a physical controller.
6. Implement uinput output behind explicit user controls and a kill switch; keep air-mouse and gamepad output disabled by default until validated.

## References

- [tapiau/Samsung-VR-Controller protocol notes](https://github.com/tapiau/Samsung-VR-Controller/blob/master/doc/protocol.md)
- [dennisonbertram/gearvr-controller protocol notes](https://github.com/dennisonbertram/gearvr-controller/blob/main/PROTOCOL.md)
- [bagobor/gearvr-controller Rust implementation and test status](https://github.com/bagobor/gearvr-controller)

The references contain different firmware observations and levels of validation. This project should preserve that distinction rather than treating every field or behaviour as universal.
