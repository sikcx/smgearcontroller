"""UI-independent controller process management. No UI owns a daemon process."""
import contextlib
import fcntl
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def process_identity(pid):
    """Linux PID plus start time, excluding zombies and reused PIDs."""
    try:
        fields = Path(f"/proc/{int(pid)}/stat").read_text().rsplit(")", 1)[1].split()
        return None if fields[0] == "Z" else fields[19]
    except (OSError, ValueError, IndexError, TypeError):
        return None


class DaemonControl:
    def __init__(self, state_dir=None, command=None):
        self.directory = Path(state_dir or Path.home() / ".cache" / "vrcontroller")
        self.command = command or self.default_command

    @staticmethod
    def default_command():
        python = ROOT / ".venv" / "bin" / "python"
        return [str(python) if os.access(python, os.X_OK) else sys.executable,
                "-u", "-m", "vrcontroller"], ROOT / "daemon"

    @contextlib.contextmanager
    def transaction(self):
        self.directory.mkdir(parents=True, exist_ok=True)
        with (self.directory / "control.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def record(self):
        try:
            record = json.loads((self.directory / "managed.json").read_text())
            pid = int(record["pid"])
            if pid > 1 and record["start"] and process_identity(pid) == record["start"]:
                return record
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return None

    def save_record(self, pid, start):
        with tempfile.NamedTemporaryFile(mode="w", dir=self.directory, delete=False) as f:
            temp = Path(f.name)
            json.dump({"pid": pid, "start": start}, f)
        try:
            temp.replace(self.directory / "managed.json")
        finally:
            temp.unlink(missing_ok=True)

    def instance_locked(self):
        try:
            with (self.directory / "daemon.lock").open("r") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return True
                fcntl.flock(f, fcntl.LOCK_UN)
        except OSError:
            pass
        return False

    @staticmethod
    def service_active():
        try:
            p = subprocess.run(["systemctl", "--user", "show", "vrcontroller.service",
                                "-p", "ActiveState", "--value"], capture_output=True,
                               text=True, timeout=2, check=False)
            return p.returncode == 0 and p.stdout.strip() in ("active", "activating", "reloading")
        except (OSError, subprocess.TimeoutExpired):
            return False

    @staticmethod
    def reachable():
        try:
            with urllib.request.urlopen("http://127.0.0.1:8765/", timeout=1) as r:
                return r.status == 200
        except (OSError, urllib.error.URLError):
            return False

    def status(self):
        record = self.record()
        online = self.reachable()
        if record:
            owner = "managed"
        elif self.service_active():
            owner = "systemd"
        elif online or self.instance_locked():
            owner = "external"
        else:
            owner = "none"
        return {"owner": owner, "reachable": online, "pid": record["pid"] if record else None,
                "last_error": self.last_error()}

    def last_error(self):
        if self.record() or not (self.directory / "managed.json").exists():
            return None
        try:
            with (self.directory / "desktop-daemon.log").open("rb") as log:
                log.seek(0, os.SEEK_END)
                log.seek(max(0, log.tell() - 2048))
                lines = log.read().decode(errors="replace").strip().splitlines()
            return lines[-1] if lines else "Daemon exited unexpectedly."
        except OSError:
            return "Daemon exited unexpectedly."

    def start(self):
        with self.transaction():
            return self._start()

    def _start(self):
        if self.record() or self.instance_locked() or self.reachable() or self.service_active():
            return {"ok": True, "message": "Existing daemon reused."}
        command, cwd = self.command()
        log_path = self.directory / "desktop-daemon.log"
        try:
            with log_path.open("ab", buffering=0) as log:
                offset = log.tell()
                process = subprocess.Popen(command, cwd=cwd, stdin=subprocess.DEVNULL,
                                           stdout=log, stderr=subprocess.STDOUT,
                                           start_new_session=True, close_fds=True)
            start = process_identity(process.pid)
            if start is None:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                process.wait()
                return {"ok": False, "message": f"Could not identify daemon process. See {log_path}"}
            try:
                self.save_record(process.pid, start)
            except OSError:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                raise
            # Reap a child that exits while this UI is open. The thread never
            # signals the daemon and does not keep the UI alive.
            threading.Thread(target=process.wait, daemon=True).start()
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    (self.directory / "managed.json").unlink(missing_ok=True)
                    with log_path.open("rb") as log:
                        log.seek(offset)
                        detail = log.read(4096).decode(errors="replace").strip()
                    return {"ok": False, "message": detail or f"Daemon exited. See {log_path}"}
                if self.reachable():
                    return {"ok": True, "message": "Daemon started."}
                time.sleep(.1)
            # A slow startup is still managed. Never kill it on a status timeout.
            return {"ok": False, "message": f"Daemon still starting. See {log_path}"}
        except OSError as exc:
            return {"ok": False, "message": str(exc)}

    def stop(self):
        with self.transaction():
            return self._stop()

    def _stop(self):
        record = self.record()
        if not record:
            if self.instance_locked() or self.reachable() or self.service_active():
                return {"ok": False, "message": "External daemon left running. Stop it through its owner."}
            return {"ok": True, "message": "Daemon is stopped."}
        pid, start = record["pid"], record["start"]
        try:
            if process_identity(pid) == start:
                os.kill(pid, signal.SIGTERM)
            deadline = time.monotonic() + 8
            while process_identity(pid) == start and time.monotonic() < deadline:
                time.sleep(.1)
            if process_identity(pid) == start:
                return {"ok": False, "message": "Daemon did not stop. Check its log."}
            (self.directory / "managed.json").unlink(missing_ok=True)
            return {"ok": True, "message": "Daemon stopped."}
        except ProcessLookupError:
            return {"ok": True, "message": "Daemon already stopped."}
        except OSError as exc:
            return {"ok": False, "message": str(exc)}

    def restart(self):
        with self.transaction():
            result = self._stop()
            return self._start() if result["ok"] else result


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("start", "stop", "restart"):
        sys.exit(2)
    try:
        result = getattr(DaemonControl(), sys.argv[1])()
    except OSError as exc:
        result = {"ok": False, "message": str(exc)}
    print(json.dumps(result))
