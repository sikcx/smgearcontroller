"""Bounded counters for the desktop's read-only input tests."""
import uuid


class InputDiagnostics:
    def __init__(self):
        self.session = uuid.uuid4().hex
        self.epoch = 0
        self.connected = False
        self.buttons = {}
        self.previous_buttons = frozenset()
        self.previous_touch = None
        self.packets = self.samples = self.touch_moves = 0
        self.gyro_sum = [0, 0, 0]
        self.gyro_squared = [0, 0, 0]

    def feed(self, packet):
        self.connected = True
        self.packets += 1
        for name in packet.buttons - self.previous_buttons:
            self.buttons[name] = self.buttons.get(name, 0) + 1
        self.previous_buttons = packet.buttons
        if packet.touch is not None and self.previous_touch is not None and packet.touch != self.previous_touch:
            self.touch_moves += 1
        self.previous_touch = packet.touch
        for sample in packet.imu:
            self.samples += 1
            for axis, value in enumerate(sample.gyro):
                self.gyro_sum[axis] += value
                self.gyro_squared[axis] += value * value

    def disconnect(self):
        if self.connected:
            self.epoch += 1
            self.connected = False
        self.previous_buttons = frozenset()
        self.previous_touch = None

    def snapshot(self):
        return {"session": self.session, "epoch": self.epoch, "packets": self.packets,
                "samples": self.samples, "buttons": dict(self.buttons), "touch_moves": self.touch_moves,
                "gyro_sum": list(self.gyro_sum), "gyro_squared": list(self.gyro_squared)}
