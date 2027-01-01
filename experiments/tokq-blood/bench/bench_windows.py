#!/usr/bin/env python3
"""What a Windows user would feel: Windows Python running tokq.py, against the
Linux binary started through wsl.exe, both on the repo at its Windows path.

    python experiments/tokq-blood/bench/bench_windows.py LINUX_PATH_TO_BINARY [--runs N]

Run it from Windows, with WSL already started: the first wsl.exe call after WSL
has shut down also boots it, which this doesn't measure. From Git Bash, set
MSYS_NO_PATHCONV=1, or it rewrites the binary's path. `python*` is whatif_tokq.py:
the same Python with a faster binary check.
"""

import argparse
import os
import statistics
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WARMUP = 3


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("binary", help="path inside WSL, for example /home/me/tokq")
    ap.add_argument("--runs", type=int, default=20)
    args = ap.parse_args()
    os.environ.update(PYTHONDONTWRITEBYTECODE="1", TOKQ_DIR=os.path.join(REPO, "tools", "tokq"))
    programs = [
        ("Windows python", [sys.executable, os.path.join(REPO, "tools", "tokq", "tokq.py")]),
        ("Windows python*", [sys.executable, os.path.join(HERE, "whatif_tokq.py")]),
        ("wsl.exe + blood", ["wsl.exe", "-e", args.binary]),
    ]
    cases = [
        ("startup (--version)", ["--version"]),
        ("one small file", ["README.md"]),
        ("dir .", ["dir", "."]),
        ("lint .", ["lint", "."]),
    ]
    print("Windows python %s, %d timed runs after %d warm-ups" % (sys.version.split()[0], args.runs, WARMUP))
    print("| case | program | median ms | IQR ms | min-max ms |")
    print("|---|---|---:|---:|---:|")

    def run(argv):
        start = time.perf_counter()
        done = subprocess.run(argv, cwd=REPO, stdin=subprocess.DEVNULL, capture_output=True)
        return (time.perf_counter() - start) * 1000, done

    for label, argv in cases:
        seen = [(name, run(prefix + argv)[1]) for name, prefix in programs]
        if len({(d.returncode, d.stdout.replace(b"\r\n", b"\n")) for _, d in seen}) != 1:
            for name, d in seen:
                print("%s: exit %d, stdout %.300r, stderr %.300r" % (name, d.returncode, d.stdout, d.stderr))
            sys.exit("outputs differ for %s" % label)
        times = {name: [] for name, _ in programs}
        for i in range(WARMUP + args.runs):
            for name, prefix in programs[i % len(programs):] + programs[:i % len(programs)]:
                ms, _ = run(prefix + argv)
                if i >= WARMUP:
                    times[name].append(ms)
        for name, _ in programs:
            q1, mid, q3 = statistics.quantiles(times[name], n=4)
            print("| %s | %s | %.0f | %.0f | %.0f-%.0f |"
                  % (label, name, mid, q3 - q1, min(times[name]), max(times[name])), flush=True)


if __name__ == "__main__":
    main()
