"""Small, testable connection-session tracker for the desktop UI."""
import time


class ConnectionHistory:
    """Track observed connected periods; this is not a BLE packet monitor."""

    def __init__(self, clock=None):
        self.clock = clock or time.monotonic
        self.connected = False
        self.connected_since = None
        self.disconnects = 0
        self.last_change = None
        self.last_reason = "Waiting for controller status"

    def update(self, state, now=None):
        now = self.clock() if now is None else float(now)
        connected = str(state).casefold() == "connected"
        if connected != self.connected:
            if connected:
                self.connected_since = now
                self.last_reason = "Controller connected"
            else:
                if self.connected:
                    self.disconnects += 1
                self.connected_since = None
                self.last_reason = "Controller disconnected"
            self.last_change = now
            self.connected = connected
        return self.snapshot(now)

    def stream_error(self, reason="Status stream unavailable", now=None):
        now = self.clock() if now is None else float(now)
        if self.connected:
            self.disconnects += 1
        self.connected = False
        self.connected_since = None
        self.last_change = now
        self.last_reason = str(reason)[:240]
        return self.snapshot(now)

    def reset(self, now=None):
        """Clear counters while preserving the currently observed connection."""
        now = self.clock() if now is None else float(now)
        self.disconnects = 0
        self.last_change = now
        self.last_reason = "Statistics reset"
        if self.connected:
            self.connected_since = now
        return self.snapshot(now)

    def snapshot(self, now=None):
        now = self.clock() if now is None else float(now)
        uptime = max(0.0, now - self.connected_since) if self.connected_since is not None else 0.0
        return {
            "connected": self.connected,
            "uptime_seconds": round(uptime, 1),
            "disconnects": self.disconnects,
            "last_change": self.last_change,
            "last_reason": self.last_reason,
        }
