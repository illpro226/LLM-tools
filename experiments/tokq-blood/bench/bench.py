#!/usr/bin/env python3
"""Benchmark the Blood port against tools/tokq/tokq.py on Linux.

    python3 experiments/tokq-blood/bench/bench.py BINARY [--runs N] [--work DIR]

Copies the tools and builds the test data under DIR (default: a temporary
directory, which should be on a Linux filesystem, not /mnt/*). For each case it
checks that the programs print the same bytes, warms up, then times them
interleaved. Times include process start; the first two rows show that floor.
`python*` is whatif_tokq.py: the same Python with a faster binary check.
"""

import argparse
import os
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WARMUP = 3
BIG_FILE_MB = 50
TREE_FILES = 12000


def copy_repo(dst):
    """The repo's tracked files, without .git or anything generated."""
    skip = shutil.ignore_patterns(".git", ".blood", "__pycache__", ".repoindex", ".claude", ".savings",
                                  ".pytest_cache", "savings_record.md", "tokq-blood")
    shutil.copytree(REPO, dst, ignore=skip)


def make_tree(root, count, rng):
    """`count` text files of 0.1 to 60 KB, about 60 to a directory, up to 4 levels deep."""
    words = [bytes(rng.choices(b"abcdefghijklmnopqrstuvwxyz_", k=rng.randrange(2, 11))) for _ in range(3000)]
    dirs = []
    for i in range(count // 60):
        parent = rng.choice(dirs) if dirs and rng.random() < 0.7 else root
        if parent.count(os.sep) - root.count(os.sep) >= 4:
            parent = root
        path = os.path.join(parent, "pkg%03d" % i)
        os.makedirs(path)
        dirs.append(path)
    total = 0
    for i in range(count):
        size = int(min(60000, max(100, rng.lognormvariate(8.0, 1.0))))
        text = b" ".join(rng.choices(words, k=size // 6))
        text = b"\n".join(text[k:k + 72] for k in range(0, len(text), 72)) + b"\n"
        name = "file%05d%s" % (i, rng.choice((".py", ".js", ".md", ".json", ".txt")))
        with open(os.path.join(rng.choice(dirs), name), "wb") as fh:
            fh.write(text)
        total += len(text)
    return total


def timed(argv, stdin_path):
    with open(stdin_path, "rb") as stdin:
        start = time.perf_counter()
        code = subprocess.call(argv, stdin=stdin, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return (time.perf_counter() - start) * 1000, code


def peak_kb(argv, stdin_path, work):
    report = os.path.join(work, "peak")
    with open(stdin_path, "rb") as stdin:
        subprocess.call(["/usr/bin/time", "-q", "-f", "%M", "-o", report, *argv], stdin=stdin,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    with open(report) as fh:
        return int(fh.read().split()[-1])


def output(argv, stdin_path):
    with open(stdin_path, "rb") as stdin:
        done = subprocess.run(argv, stdin=stdin, capture_output=True)
    return done.returncode, done.stdout, done.stderr


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("binary")
    ap.add_argument("--runs", type=int, default=30)
    ap.add_argument("--work")
    args = ap.parse_args()
    binary = os.path.abspath(args.binary)
    rng = random.Random(1)

    with tempfile.TemporaryDirectory(dir=args.work) as work:
        tool_dir = os.path.join(work, "tool")
        os.makedirs(tool_dir)
        shutil.copy(os.path.join(REPO, "tools", "tokq", "tokq.py"), tool_dir)
        shutil.copy(os.path.join(HERE, "whatif_tokq.py"), tool_dir)
        os.environ.update(TOKQ_DIR=tool_dir, PYTHONDONTWRITEBYTECODE="1")
        os.environ.pop("TOKQ_TOKENIZER", None)
        local_bin = os.path.join(work, "tokq")
        shutil.copy(binary, local_bin)

        repo, tree = os.path.join(work, "repo"), os.path.join(work, "tree")
        copy_repo(repo)
        tree_bytes = make_tree(tree, TREE_FILES, rng)
        small, big = os.path.join(work, "small.md"), os.path.join(work, "big.log")
        shutil.copy(os.path.join(REPO, "README.md"), small)
        line = b"2026-01-01 00:00:00 INFO worker finished job in 12 ms\n"
        with open(big, "wb") as fh:
            fh.write(line * (BIG_FILE_MB * 1024 * 1024 // len(line)))

        programs = [
            ("python", [sys.executable, os.path.join(tool_dir, "tokq.py")]),
            ("python*", [sys.executable, os.path.join(tool_dir, "whatif_tokq.py")]),
            ("blood", [local_bin]),
        ]
        null = os.devnull
        cases = [
            ("startup (--help)", ["--help"], null),
            ("one small file (%d KB)" % (os.path.getsize(small) // 1024), [small], null),
            ("one large file (%d MB)" % BIG_FILE_MB, [big], null),
            ("stdin, small", ["-"], small),
            ("stdin, %d MB" % BIG_FILE_MB, ["-"], big),
            ("dir, this repo", ["dir", repo], null),
            ("dir, %d files" % TREE_FILES, ["dir", tree], null),
            ("lint, one large file", ["lint", big], null),
            ("lint, this repo", ["lint", repo], null),
            ("lint, %d files" % TREE_FILES, ["lint", tree], null),
        ]
        repo_files = sum(len(f) for _, _, f in os.walk(repo))
        print("python %s, %d timed runs after %d warm-ups" % (sys.version.split()[0], args.runs, WARMUP))
        print("repo copy: %d files; tree: %d files, %.0f MB" % (repo_files, TREE_FILES, tree_bytes / 1e6))
        print("binary: %d KB\n" % (os.path.getsize(local_bin) // 1024))
        print("| case | program | median ms | IQR ms | min-max ms | peak MB | python / this |")
        print("|---|---|---:|---:|---:|---:|---:|")

        for name, argv in (("/bin/true", ["/bin/true"]), ("python3 -c pass", [sys.executable, "-c", "pass"])):
            t = [timed(argv, null)[0] for _ in range(args.runs + WARMUP)][WARMUP:]
            q1, mid, q3 = statistics.quantiles(t, n=4)
            print("| (process start) | %s | %.2f | %.2f | %.2f-%.2f | %.1f | |"
                  % (name, mid, q3 - q1, min(t), max(t), peak_kb(argv, null, work) / 1024))

        for label, argv, stdin_path in cases:
            outputs = {output(prefix + argv, stdin_path) for _, prefix in programs}
            if len(outputs) != 1:
                sys.exit("outputs differ for %s" % label)
            times = {name: [] for name, _ in programs}
            for i in range(WARMUP + args.runs):
                order = programs[i % len(programs):] + programs[:i % len(programs)]
                for name, prefix in order:
                    ms, _ = timed(prefix + argv, stdin_path)
                    if i >= WARMUP:
                        times[name].append(ms)
            base = statistics.median(times["python"])
            for name, prefix in programs:
                t = times[name]
                q1, mid, q3 = statistics.quantiles(t, n=4)
                print("| %s | %s | %.2f | %.2f | %.2f-%.2f | %.1f | %.1fx |"
                      % (label, name, mid, q3 - q1, min(t), max(t),
                         peak_kb(prefix + argv, stdin_path, work) / 1024, base / mid), flush=True)


if __name__ == "__main__":
    main()
