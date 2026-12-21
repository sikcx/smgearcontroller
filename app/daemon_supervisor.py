"""Keep a dashboard-owned daemon alive only while its parent pipe is open."""
import ctypes
import os
import select
import signal
import subprocess
import sys


def main():
    stopping = False

    def stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    parent = os.getpid()

    def bind_to_parent():
        # Linux terminates the child if the supervisor itself dies.
        if ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGTERM, 0, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), "prctl failed")
        if os.getppid() != parent:
            os._exit(1)

    if len(sys.argv) < 2:
        print("Supervisor requires a daemon command.", file=sys.stderr, flush=True)
        return 2
    print("Supervisor starting daemon.", flush=True)
    child = subprocess.Popen(sys.argv[1:], stdin=subprocess.DEVNULL,
                             preexec_fn=bind_to_parent)
    try:
        while not stopping and child.poll() is None:
            readable, _, _ = select.select([sys.stdin], [], [], 0.25)
            if readable and not os.read(sys.stdin.fileno(), 1):
                break
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
    print(f"Daemon exited with status {child.returncode}.", flush=True)
    return child.returncode if child.returncode is not None and child.returncode >= 0 else 1


if __name__ == "__main__":
    sys.exit(main())
