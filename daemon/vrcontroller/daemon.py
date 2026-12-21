"""Keep a BLE connection to the controller and replay its input through uinput."""
import asyncio
import logging
import time
from collections import deque
from typing import Optional

from bleak import BleakClient, BleakScanner
from bleak.exc import BleakDeviceNotFoundError, BleakError
from evdev import UInput, ecodes

from . import bluez, protocol
from .config import Config
from .mapper import Mapper
from .desktop_output import DesktopOutput
from .input_diagnostics import InputDiagnostics

log = logging.getLogger("vrcontroller")

CONNECT_TIMEOUT = 20.0
SCAN_TIMEOUT = 30.0  # per scan; the loop keeps scanning until home wakes the controller
RETRY_DELAY = 2.0
KEEPALIVE_INTERVAL = 1.0
START_ACK_TIMEOUT = 3.0
FIRST_PACKET_TIMEOUT = 8.0
PACKET_STALE_TIMEOUT = 5.0
BATTERY_UUID = "00002a19-0000-1000-8000-00805f9b34fb"
# Connected, then dropped while BlueZ reads the services: the controller rejected our stored key,
# i.e. it forgot the pairing. After this many in a row, pair again (if auto_pair is on).
LOST_BOND_ATTEMPTS = 3
LOST_BOND_MESSAGE = "failed to discover services"


def stopping() -> bool:
    """True once the task was cancelled (SIGINT/SIGTERM).

    Cleanup code in bleak/dbus-fast can replace the CancelledError with another error
    (seen: EOFError while disconnecting), so retry loops must check this before retrying.
    """
    task = asyncio.current_task()
    return task is not None and task.cancelling() > 0


def event_name(etype: int, code: int) -> str:
    name = ecodes.bytype[etype].get(code, str(code))
    return name if isinstance(name, str) else name[0]  # aliases come as a tuple


def stream_stalled(last_packet_at: Optional[float], stream_started_at: float,
                   now: float) -> bool:
    """Whether the current BLE session has failed to produce fresh telemetry."""
    if last_packet_at is None:
        return now - stream_started_at > FIRST_PACKET_TIMEOUT
    return now - last_packet_at > PACKET_STALE_TIMEOUT


class Daemon:
    def __init__(self, config: Config, address: str, path: str):
        self.address = address
        self.path = path
        self.mapper = Mapper(config)
        self.ui = UInput(self.mapper.capabilities(), name="Gear VR Controller (vrcontroller)")
        # ui.device stays None when /dev/input/event* is not readable by us (normal without
        # the input group); the device is created all the same.
        node = self.ui.device.path if self.ui.device else "event node not readable"
        log.info("virtual input device '%s' created (%s)", self.ui.name, node)
        self.config = config
        self.packets = 0
        self.events = 0
        self.last: Optional[protocol.Packet] = None
        self.raw = b""
        self.state = "starting"
        self.battery: Optional[int] = None
        self.packet_times: deque[float] = deque(maxlen=200)
        self.motion_packets = deque(maxlen=16)
        self.motion_sequence = 0
        self.telemetry_event = asyncio.Event()
        self.last_packet_monotonic: Optional[float] = None
        self.recent_events: deque[tuple[float, str, int]] = deque(maxlen=40)
        self._debug_packet_samples = 0
        self._last_debug_packet_at: Optional[float] = None
        self._vr_mode_ack = asyncio.Event()
        self.desktop_output = DesktopOutput()
        self.input_diagnostics = InputDiagnostics()

    def emit(self, events):
        now = time.time()
        for etype, code, value in events:
            self.ui.write(etype, code, value)
            if etype != ecodes.EV_SYN:
                self.recent_events.append((now, event_name(etype, code), value))
        self.events += len(events)

    def motion_since(self, sequence):
        """Return IMU samples not yet delivered to a local status client."""
        # A stalled client must not replay a burst of old pointer movement.
        if sequence is None or sequence > self.motion_sequence or self.motion_sequence - sequence > 4:
            packets = (samples for _, samples in list(self.motion_packets)[-1:])
        else:
            packets = (samples for seq, samples in self.motion_packets if seq > sequence)
        return self.motion_sequence, [sample for samples in packets for sample in samples]

    def snapshot(self) -> dict:
        """Current state for the status page."""
        now = time.monotonic()
        rate = sum(1 for t in self.packet_times if now - t <= 1.0)
        p = self.last
        return {
            "state": self.state,
            "address": self.address,
            "battery": self.battery,
            "rate": rate,
            "desktop_output": self.desktop_output.status(),
            "packet": None if p is None else {
                "touch": p.touch,
                "buttons": sorted(p.buttons),
                "imu": [{"t": s.timestamp, "accel": s.accel, "gyro": s.gyro} for s in p.imu],
                "mag": p.mag,
                "raw": self.raw.hex(),
            },
            "events": list(self.recent_events),
            "config": {
                "scroll_modifier": self.config.scroll_modifier,
                "buttons": {name: [event_name(ecodes.EV_KEY, c) for c in codes]
                            for name, codes in self.config.buttons.items()},
            },
        }

    def on_data(self, _, data: bytearray) -> None:
        # The controller acknowledges VR mode on the data characteristic with
        # the same two-byte command. It is a handshake response, not telemetry.
        if bytes(data) == protocol.CMD_VR_MODE:
            log.debug("received VR-mode acknowledgement %s", data.hex())
            self._vr_mode_ack.set()
            return
        if len(data) != protocol.PACKET_LEN:
            log.debug("ignoring %d-byte notification %s", len(data), data.hex())
            return
        self.packets += 1
        packet_at = time.monotonic()
        if self._last_debug_packet_at is not None:
            gap = packet_at - self._last_debug_packet_at
            if gap > 0.5:
                log.warning("telemetry packet gap: %.3fs (packet size %d)", gap, len(data))
        self._last_debug_packet_at = packet_at
        if self._debug_packet_samples < 3:
            log.debug("telemetry sample %d: %s", self._debug_packet_samples + 1,
                      bytes(data).hex())
            self._debug_packet_samples += 1
        self.packet_times.append(packet_at)
        self.last_packet_monotonic = packet_at
        self.raw = bytes(data)
        self.last = protocol.decode(self.raw)
        self.input_diagnostics.feed(self.last)
        self.motion_sequence += 1
        self.motion_packets.append((self.motion_sequence, [
            {"t": sample.timestamp, "gyro": sample.gyro} for sample in self.last.imu
        ]))
        event = self.telemetry_event
        self.telemetry_event = asyncio.Event()
        event.set()
        self.emit(self.mapper.feed(self.last))
        self.desktop_output.feed(self.last)

    async def report(self, interval: float = 5.0) -> None:
        while True:
            await asyncio.sleep(interval)
            p = self.last
            log.info("%.1f packets/s, %d events; touch=%s buttons=%s",
                     self.packets / interval, self.events, p.touch if p else None,
                     ",".join(sorted(p.buttons)) if p else None)
            self.packets = self.events = 0

    async def session(self) -> None:
        """One connection: start the stream, keep it alive until disconnect."""
        disconnected = asyncio.Event()
        self.last_packet_monotonic = None
        self.state = "connecting"
        if await bluez.is_connected(self.path):
            # Already connected (e.g. by bluetoothctl): it does not advertise, so a scan
            # would never find it. Use the BlueZ object directly.
            device = bluez.ble_device(self.address, self.path)
        else:
            # Asleep or just woken: BlueZ only connects after it has seen an advert.
            self.state = "scanning (press home to wake the controller)"
            device = await BleakScanner.find_device_by_address(self.address, timeout=SCAN_TIMEOUT)
            if device is None:
                raise BleakDeviceNotFoundError(self.address, "not advertising")
        client = BleakClient(device, disconnected_callback=lambda _: disconnected.set(),
                             timeout=CONNECT_TIMEOUT)
        async with client:
            log.info("connected to %s", self.address)
            self.state = "connected"
            try:
                self.battery = (await client.read_gatt_char(BATTERY_UUID))[0]
            except BleakError as ex:
                log.debug("battery read failed: %s", ex)
            await client.start_notify(protocol.DATA_UUID, self.on_data)
            # Some controller firmware needs the VR-mode acknowledgement before
            # sensor mode is enabled. Sending both commands back-to-back can leave
            # the high-rate stream running briefly and then stopping.
            self._vr_mode_ack.clear()
            await client.write_gatt_char(protocol.CMD_UUID, protocol.CMD_VR_MODE,
                                         response=True)
            try:
                await asyncio.wait_for(self._vr_mode_ack.wait(), START_ACK_TIMEOUT)
            except asyncio.TimeoutError as ex:
                raise BleakError(
                    f"controller did not acknowledge VR mode within {START_ACK_TIMEOUT:.0f}s"
                ) from ex
            await client.write_gatt_char(protocol.CMD_UUID, protocol.CMD_SENSOR,
                                         response=True)
            stream_started_at = time.monotonic()
            while not disconnected.is_set():
                try:
                    await asyncio.wait_for(disconnected.wait(), KEEPALIVE_INTERVAL)
                except asyncio.TimeoutError:
                    await client.write_gatt_char(protocol.CMD_UUID, protocol.CMD_KEEPALIVE,
                                                 response=True)
                    now = time.monotonic()
                    last_packet = self.last_packet_monotonic
                    if stream_stalled(last_packet, stream_started_at, now):
                        if last_packet is None:
                            raise BleakError(
                                f"telemetry stream did not start within {FIRST_PACKET_TIMEOUT:.0f}s"
                            )
                        age = now - last_packet
                        raise BleakError(
                            f"telemetry stream stalled (last packet {age:.1f}s ago)"
                        )
        self.state = "disconnected"
        log.info("disconnected")

    async def repair(self) -> None:
        """The controller forgot the pairing: remove ours and pair again."""
        log.warning("controller keeps dropping the connection during setup; "
                    "it probably lost the pairing, pairing again")
        self.state = "pairing again (controller lost the pairing)"
        found = await bluez.pair_controller(bluez.PAIR_SCAN_TIMEOUT, remove_paths=(self.path,))
        if found:
            self.address, self.path = found

    async def run(self) -> None:
        waiting_logged = False
        lost_bond = 0
        reporter = asyncio.create_task(self.report())
        try:
            while True:
                try:
                    await self.session()
                    waiting_logged = False
                    lost_bond = 0
                except (BleakError, asyncio.TimeoutError, EOFError, OSError, bluez.BluezError) as ex:
                    if stopping():
                        raise asyncio.CancelledError from ex
                    lost_bond = lost_bond + 1 if LOST_BOND_MESSAGE in str(ex) else 0
                    if lost_bond >= LOST_BOND_ATTEMPTS and self.config.auto_pair:
                        lost_bond = 0
                        try:
                            await self.repair()
                        except (BleakError, bluez.BluezError) as e:
                            log.warning("pairing again failed: %s", e)
                        continue
                    level = logging.DEBUG if waiting_logged else logging.INFO
                    log.log(level, "controller not reachable (%s: %s); press home to wake it",
                            type(ex).__name__, ex)
                    waiting_logged = True
                    self.state = f"not connected ({type(ex).__name__}: {ex})"
                finally:
                    self.emit(self.mapper.release_all())
                    self.desktop_output.release()
                    self.input_diagnostics.disconnect()
                await asyncio.sleep(RETRY_DELAY)
        finally:
            reporter.cancel()
            self.emit(self.mapper.release_all())
            self.desktop_output.release()
            self.ui.close()
