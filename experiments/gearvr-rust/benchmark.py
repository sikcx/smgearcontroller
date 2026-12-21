#!/usr/bin/env python3
"""Compare Rust and the existing Python gyro processor on identical packets."""
import argparse
import json
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def fixture(path, count):
    tick = 0xffff0000
    with path.open("w") as output:
        for p in range(count):
            samples = []
            for j in range(3):
                tick = (tick + (30000 if p and p % 113 == 0 and j == 0 else 4800)) & 0xffffffff
                n = p * 3 + j
                x = (n * 37 % 1200) - 600
                y = (n * 19 % 600) - 300
                z = 3000 if p % 157 == 0 else (n * 53 % 1800) - 900
                samples.append(f"{tick},{x},{y},{z}")
            output.write(";".join(samples) + "\n")


def peak_kib():
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1])
    return 0


def python_worker(path, iterations, mode):
    sys.path.insert(0, str(ROOT))
    from app.gyro_motion import GyroMotion
    packets = []
    for line in path.read_text().splitlines():
        packet = []
        for sample in line.split(";"):
            tick, x, y, z = map(int, sample.split(","))
            packet.append({"t": tick, "gyro": [x, y, z]})
        packets.append(packet)
    settings = {}
    offset = {}
    checksum = 0
    start = time.perf_counter_ns()
    for _ in range(iterations):
        motion = GyroMotion()
        for packet in packets:
            x, y = motion.update(packet, settings, offset)
            checksum += x * 31 + y
            if mode == "trace":
                print(f"{x},{y}")
    elapsed = time.perf_counter_ns() - start
    if mode == "bench":
        print(json.dumps({"elapsed_ns": elapsed, "packets": len(packets) * iterations,
                          "checksum": checksum, "peak_rss_kib": peak_kib()}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packets", type=int, default=4096)
    parser.add_argument("--iterations", type=int, default=10)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if min(args.packets, args.iterations, args.repeats) < 1:
        parser.error("all counts must be positive")
    subprocess.run(["cargo", "build", "--release", "--offline", "--no-default-features",
                    "--bin", "gearvr-motion"], cwd=HERE, check=True)
    rust = str(HERE / "target/release/gearvr-motion")
    with tempfile.TemporaryDirectory(prefix="gearvr-motion-bench-") as tmp:
        path = Path(tmp) / "packets.txt"
        fixture(path, args.packets)
        commands = {"Python": [sys.executable, str(Path(__file__).resolve()), "--worker"],
                    "Rust": [rust]}

        def run(name, iterations, mode):
            return subprocess.check_output(commands[name] + [str(path), str(iterations), mode], text=True)

        py_trace = run("Python", 1, "trace").splitlines()
        rs_trace = run("Rust", 1, "trace").splitlines()
        mismatches = sum(a != b for a, b in zip(py_trace, rs_trace)) + abs(len(py_trace) - len(rs_trace))
        print(f"Output parity: {len(py_trace)} packets, {mismatches} mismatches", flush=True)
        results = {name: [] for name in commands}
        for _ in range(args.repeats):
            for name in commands:
                results[name].append(json.loads(run(name, args.iterations, "bench")))
        summary = {}
        for name, runs in results.items():
            ns = statistics.median(r["elapsed_ns"] / r["packets"] for r in runs)
            rss = statistics.median(r["peak_rss_kib"] for r in runs) / 1024
            checksums = sorted(set(r["checksum"] for r in runs))
            summary[name] = ns
            print(f"{name}: {ns / 1000:.2f} us/packet, {1e9 / ns:,.0f} packets/s, "
                  f"{rss:.2f} MiB peak RSS, checksum {checksums}", flush=True)
        print(f"Processing speedup: {summary['Python'] / summary['Rust']:.2f}x")
        if mismatches:
            sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--worker":
        python_worker(Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4])
    else:
        main()
