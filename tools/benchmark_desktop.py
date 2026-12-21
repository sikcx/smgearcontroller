#!/usr/bin/env python3
"""Measure isolated idle UI processes. Does not start a controller daemon."""
import argparse
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HZ = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")


def processes():
    result = {}
    for path in Path("/proc").iterdir():
        if not path.name.isdigit():
            continue
        try:
            fields = (path / "stat").read_text().rsplit(")", 1)[1].split()
            if fields[0] != "Z":
                result[int(path.name)] = (int(fields[1]), int(fields[11]) + int(fields[12]),
                                          int(fields[21]) * PAGE)
        except (OSError, ValueError, IndexError):
            pass
    return result


def sample(roots):
    table = processes()
    selected = set(roots) & table.keys()
    while True:
        children = {pid for pid, (parent, _, _) in table.items() if parent in selected}
        if children <= selected:
            break
        selected |= children
    return len(selected), sum(table[p][1] for p in selected), sum(table[p][2] for p in selected)


def measure(roots, seconds):
    before = sample(roots)
    start = time.monotonic()
    rss = []
    counts = []
    while time.monotonic() - start < seconds:
        time.sleep(.25)
        count, _, memory = sample(roots)
        counts.append(count)
        rss.append(memory)
    after = sample(roots)
    elapsed = time.monotonic() - start
    return {"processes": round(sum(counts) / len(counts), 1),
            "rss_mib": round(sum(rss) / len(rss) / 2**20, 1),
            "cpu_percent_one_core": round((after[1] - before[1]) / HZ / elapsed * 100, 2)}


def stop(process):
    if process.poll() is not None:
        return
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    except ProcessLookupError:
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=float, default=5)
    parser.add_argument("--browser", default=shutil.which("chromium") or shutil.which("firefox"))
    args = parser.parse_args()
    if args.seconds < 1:
        parser.error("--seconds must be at least 1")
    with tempfile.TemporaryDirectory(prefix="gearvr-benchmark-") as temp:
        env = dict(os.environ, HOME=temp, XDG_CONFIG_HOME=temp + "/config",
                   XDG_CACHE_HOME=temp + "/cache", PYTHONDONTWRITEBYTECODE="1",
                   GEARVR_DESKTOP_BENCHMARK="1", GEARVR_NO_BROWSER="1")
        def launch(command, extra=None):
            return subprocess.Popen(command, cwd=ROOT, env=dict(env, **(extra or {})),
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL, start_new_session=True)
        native = launch(["./desktop.sh"])
        try:
            time.sleep(3)
            print("GTK:", measure([native.pid], args.seconds) if native.poll() is None
                  else f"unavailable (exit {native.returncode})", flush=True)
        finally:
            stop(native)
        if not args.browser:
            print("Browser: unavailable (no browser executable)")
            return
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        server = launch([sys.executable, "app/server.py"], {"GEARVR_DASHBOARD_PORT": str(port)})
        browser = None
        try:
            time.sleep(1)
            name = Path(args.browser).name.lower()
            url = f"http://127.0.0.1:{port}"
            if "firefox" in name:
                command = [args.browser, "--headless", "--profile", temp + "/firefox", url]
                Path(temp + "/firefox").mkdir()
            else:
                command = [args.browser, "--headless", "--disable-gpu", "--no-first-run",
                           "--no-default-browser-check", "--disable-background-networking",
                           "--user-data-dir=" + temp + "/chromium", url]
            browser = launch(command)
            time.sleep(3)
            if server.poll() is not None or browser.poll() is not None:
                print("Browser: unavailable (server or browser exited)", flush=True)
            else:
                print("Browser dashboard + headless browser:", measure([server.pid, browser.pid], args.seconds),
                      flush=True)
        finally:
            if browser:
                stop(browser)
            stop(server)
    print("RSS sums may double-count shared pages. Headless browser results are not a visible-window benchmark.")


if __name__ == "__main__":
    main()
