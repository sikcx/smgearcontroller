"""Share the daemon's instance lock with the optional passive browser session."""
import fcntl
import threading
from pathlib import Path


class PassiveSessionLease:
    def __init__(self, path=None):
        self.path = Path(path or Path.home() / ".cache" / "vrcontroller" / "daemon.lock")
        self.lock = threading.RLock()
        self.file = None

    def acquire(self):
        with self.lock:
            if self.file:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle = self.path.open("a")
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                handle.close()
                raise RuntimeError("Controller daemon or another session is already running.") from exc
            self.file = handle

    def release(self):
        with self.lock:
            if self.file:
                self.file.close()
                self.file = None


lease = PassiveSessionLease()
