"""Local status page: GET / serves the page, GET /events streams daemon state (SSE)."""
import asyncio
import json
import logging
from pathlib import Path
from .input_diagnostics import InputDiagnostics

log = logging.getLogger("vrcontroller")

PAGE = Path(__file__).with_name("status.html")
UPDATE_INTERVAL = 0.05  # idle heartbeat; new packets wake clients immediately
DESKTOP_INTERVAL = 0.2  # at most five display updates per second


def desktop_snapshot(daemon):
    """Small, display-only snapshot. Input processing stays in the daemon."""
    snapshot = daemon.snapshot()
    packet = snapshot.get("packet") or {}
    source = getattr(daemon, "daemon", daemon)
    diagnostics = getattr(source, "input_diagnostics", None)
    return {"state": snapshot.get("state"), "address": snapshot.get("address"),
            "battery": snapshot.get("battery"), "rate": snapshot.get("rate", 0),
            "buttons": packet.get("buttons", []), "touch": packet.get("touch"),
            "imu": (packet.get("imu") or [])[-1:],
            "desktop_output": snapshot.get("desktop_output", {}),
            "events": snapshot.get("events", [])[-40:],
            "diagnostics": diagnostics.snapshot() if isinstance(diagnostics, InputDiagnostics) else None}


class StatusServer:
    def __init__(self, daemon, host: str = "127.0.0.1", port: int = 8765):
        self.daemon = daemon
        self.host = host
        self.port = port

    async def start(self) -> asyncio.AbstractServer:
        server = await asyncio.start_server(self.handle, self.host, self.port)
        log.info("status page: http://%s:%d/", self.host, self.port)
        return server

    async def handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            request = await reader.readline()
            while (await reader.readline()) not in (b"\r\n", b"\n", b""):
                pass  # skip headers
            parts = request.decode("latin-1").split()
            path = parts[1] if len(parts) > 1 else "/"
            if path == "/":
                body = PAGE.read_bytes()
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
                             b"Cache-Control: no-store\r\n"
                             b"Content-Length: %d\r\nConnection: close\r\n\r\n" % len(body) + body)
            elif path == "/desktop-status":
                body = json.dumps(desktop_snapshot(self.daemon)).encode()
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n"
                             b"Cache-Control: no-store\r\nContent-Length: %d\r\n"
                             b"Connection: close\r\n\r\n" % len(body) + body)
            elif path == "/desktop-events":
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
                             b"Cache-Control: no-store\r\nConnection: keep-alive\r\n\r\n")
                previous = None
                loop = asyncio.get_running_loop()
                last_sent = 0
                while True:
                    source = getattr(self.daemon, "daemon", self.daemon)
                    event = getattr(source, "telemetry_event", None)
                    # Coalesce high-rate notifications for display only.
                    await asyncio.sleep(max(0, DESKTOP_INTERVAL - (loop.time() - last_sent)))
                    data = json.dumps(desktop_snapshot(self.daemon), separators=(",", ":"))
                    if data != previous or loop.time() - last_sent >= 2:
                        writer.write(f"data: {data}\n\n".encode())
                        await writer.drain()
                        previous = data
                        last_sent = loop.time()
                    if event is None:
                        await asyncio.sleep(2)
                    else:
                        try:
                            await asyncio.wait_for(event.wait(), 2)
                        except asyncio.TimeoutError:
                            pass
                    await asyncio.sleep(DESKTOP_INTERVAL)
            elif path == "/events":
                writer.write(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n"
                             b"Cache-Control: no-store\r\nConnection: keep-alive\r\n\r\n")
                sequence = None
                previous_source = None
                while True:
                    source = getattr(self.daemon, "daemon", self.daemon)
                    if source is not previous_source:
                        sequence = None
                        previous_source = source
                    snapshot = self.daemon.snapshot()
                    if source is not None and hasattr(source, "motion_since"):
                        sequence, snapshot["imu_batch"] = source.motion_since(sequence)
                    event = getattr(source, "telemetry_event", None)
                    data = json.dumps(snapshot, separators=(",", ":"))
                    writer.write(f"data: {data}\n\n".encode())
                    await writer.drain()
                    if event is None:
                        await asyncio.sleep(UPDATE_INTERVAL)
                    else:
                        try:
                            await asyncio.wait_for(event.wait(), UPDATE_INTERVAL)
                        except asyncio.TimeoutError:
                            pass
            else:
                writer.write(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n"
                             b"Connection: close\r\n\r\n")
            await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError):
            pass  # browser closed the tab
        finally:
            writer.close()
