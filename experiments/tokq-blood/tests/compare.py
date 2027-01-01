#!/usr/bin/env python3
"""Compare the Blood port with tools/tokq/tokq.py byte for byte.

    python3 experiments/tokq-blood/tests/compare.py BINARY [REPO_COPY]

Each case runs both programs in the same directory with the same arguments,
stdin and environment, and compares stdout, stderr and exit code. Exits 1 if
any case differs other than those listed under "known differences", which are
run too and printed.
"""

import os
import random
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
TOOL = os.path.join(REPO, "tools", "tokq", "tokq.py")
FIXTURES = os.path.join(REPO, "tools", "tokq", "tests", "fixtures")
SEED = 20261231


def put(root, name, data):
    path = os.path.join(os.fsencode(root), os.fsencode(name))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


def build_corpus(root, rng):
    """Edge-case files, then random ones."""
    put(root, "empty.txt", b"")
    put(root, "one.txt", b"x")
    put(root, "plain.txt", b"hello world\n" * 50)
    put(root, "crlf.txt", b"line one\r\nline two\r\n\r\nlast" * 40)
    put(root, "cr.txt", b"a\rb\rc\r" * 400)
    put(root, "nul.bin", b"abc\0def")
    put(root, "late_nul.bin", b"a" * 8192 + b"\0")
    put(root, "controls_at_limit.dat", b"\x01" * 3 + b"a" * 7)
    put(root, "controls_over.dat", b"\x01" * 4 + b"a" * 6)
    put(root, "latin1.txt", "d\u00e9j\u00e0 vu\n".encode("latin-1") * 300)
    put(root, "bad_utf8.txt", b"ok \xff\xfe \xc3( \xe2\x82 end\n" * 200)
    put(root, "utf8.txt", "\u65e5\u672c\u8a9e \u2014 \U0001f600\n".encode() * 200)
    put(root, "bom.txt", b"\xef\xbb\xbfhello\n")
    put(root, "h\u00e9llo w\u00f6rld.txt", b"x" * 400)
    put(root, "\u65e5\u672c/\u8a9e.py", b"y = 1\n" * 4000)
    put(root, "\U0001f600.json", b'{"a": 1}\n' * 3000)
    put(root, b"raw_\xff\xfe.txt", b"z" * 777)
    put(root, b"dir_\xe2\x82/in\xc3ner.txt", b"q" * 50000)
    put(root, b"ties/\xff", b"1234")
    put(root, "ties/\ue000", b"1234")
    put(root, "ties/\ud7ff", b"1234")
    put(root, "ties/\U00010000", b"1234")
    put(root, "ties/a b", b"1234")
    put(root, "ties/A", b"1234")
    put(root, "zero/only_empty", b"")
    put(root, "new\nline.txt", b"n" * 100)
    put(root, "tab\tname.txt", b"n" * 100)
    put(root, "-dash.txt", b"d" * 100)
    put(root, "--", b"d" * 200)
    put(root, "-5", b"d" * 300)
    put(root, "back\\slash.txt", b"b" * 100)
    put(root, "node_modules/x.js", b"skip")
    put(root, "a/b/c/d/e/deep.txt", b"deep" * 1000)
    put(root, "a/b/side.txt", b"side" * 10)
    put(root, "a-b/x.txt", b"order")
    put(root, "a.b/x.txt", b"order")
    put(root, "a/node_modules", b"a file with a skipped name")
    for name in ("package-lock.json", "go.sum", "Cargo.lock", "cargo.lock", "x.min.js", ".min.js",
                 "app.bundle.js", "X.MIN.JS"):
        put(root, "names/" + name, b"short\n")
    for name in ("d.JSON", ".json", "..json", "a.json.py", "noext", "t.toml", "l.Log", "dot.", "a.yml"):
        put(root, "exts/" + name, b"key: value\n" * 2000)
    # Lint thresholds, one step either side.
    put(root, "lines/500.txt", b"a" * 500)
    put(root, "lines/501.txt", b"a" * 501)
    put(root, "lines/501nl.txt", b"a" * 501 + b"\n")
    put(root, "lines/avg200.txt", b"a" * 598 + b"\n\n\n")
    put(root, "lines/avg201.txt", b"a" * 601 + b"\n\n\n")
    put(root, "lines/long.txt", b"word " * 40000)
    put(root, "lines/long_then_short.txt", b"w" * 65530 + b"\nabcde" + b"x" * 90000)
    put(root, "lines/cut_at_newline.txt", b"w" * 65535 + b"\n" + b"x" * 90000)
    put(root, "lines/cut_at_cr.txt", b"w" * 65535 + b"\r\n" + b"x" * 90000)
    put(root, "lines/exact_sample.txt", b"w" * 65536)
    # Exactly 5.5 bits/byte: 16 symbols at 1/32 and 32 at 1/64. Then just over.
    symbols = bytes(range(160, 176)) * 2 + bytes(range(176, 208))
    put(root, "entropy/exact.txt", b"".join(symbols for _ in range(32)))
    put(root, "entropy/over.txt", b"".join(symbols for _ in range(32)) + bytes(range(208, 224)) * 2)
    put(root, "entropy/small.txt", bytes(rng.randrange(128, 256) for _ in range(1023)))
    put(root, "entropy/just.txt", bytes(rng.randrange(128, 256) for _ in range(1024)))
    for size in (8191, 8192, 8193, 65535, 65536, 65537):
        put(root, "sizes/%d.txt" % size, (b"some words here\n" * 5000)[:size])

    os.symlink("plain.txt", os.path.join(root, "link.txt"))
    os.symlink("a", os.path.join(root, "linkdir"))
    os.symlink("nowhere", os.path.join(root, "dangling"))
    os.symlink("loop", os.path.join(root, "loop"))
    os.makedirs(os.path.join(root, "empty_dir"))
    put(root, "locked/secret.txt", b"s" * 100)
    os.chmod(os.path.join(root, "locked", "secret.txt"), 0)
    put(root, "nolist/inside.txt", b"s" * 100)
    os.chmod(os.path.join(root, "nolist"), 0)
    put(root, "nostat/inside.txt", b"s" * 100)
    os.chmod(os.path.join(root, "nostat"), 0o444)

    alphabets = [b"abc \n", b"\r\n", bytes(range(32, 127)) + b"\n", bytes(range(256)),
                 bytes(range(128, 256)) + b"\n", b"0123456789abcdef", b"ab\x01\x02\n", b"x" * 400 + b"\n"]
    exts = ["", ".py", ".json", ".CSV", ".min.js", ".txt", ".tar.gz"]
    for i in range(1500):
        alphabet = rng.choice(alphabets)
        size = int(10 ** rng.uniform(0, 5.1))
        data = bytes(rng.choices(alphabet, k=min(size, 70000)))
        if size > 70000:
            data += data[: size - 70000]
        put(root, "random/%02d/f%04d%s" % (i % 23, i, rng.choice(exts)), data)


def fixed_cases(repo_copy):
    fx = lambda name: os.path.join(FIXTURES, name)
    names = sorted(os.listdir(FIXTURES))
    files = [fx(n) for n in names if os.path.isfile(fx(n))]
    yield from (["--help"], ["-h"], ["dir", "-h"], ["lint", "--help"], ["--version"], ["dir", "--version"],
                ["lint", "--version"], [], ["dir"], ["lint"])
    yield files
    yield ["lint", *files]
    yield ["dir", FIXTURES]
    yield ["lint", FIXTURES, "--budget", "100"]
    everything = ["empty.txt", "one.txt", "plain.txt", "crlf.txt", "cr.txt", "nul.bin", "late_nul.bin",
                  "controls_at_limit.dat", "controls_over.dat", "latin1.txt", "bad_utf8.txt", "utf8.txt",
                  "bom.txt", "h\u00e9llo w\u00f6rld.txt", "\u65e5\u672c/\u8a9e.py", "\U0001f600.json",
                  b"raw_\xff\xfe.txt", b"dir_\xe2\x82/in\xc3ner.txt", "new\nline.txt", "tab\tname.txt",
                  "./-dash.txt", "link.txt", "a/../plain.txt", "sizes/8192.txt", "lines/long.txt",
                  "/proc/self/limits", "/dev/null"]
    bad = ["missing.txt", "missing/dir/x", "plain.txt/", "plain.txt/x", "dangling", "loop", "locked/secret.txt",
           "nolist/inside.txt", "nostat/inside.txt", "", "a" * 300, "a/" * 2100, b"no_\xff\xfe", "nope \u65e5",
           "a", ".", "linkdir", "/", b"dir_\xe2\x82", "empty_dir/"]
    for name in everything + bad:
        yield [name]
        yield ["lint", name] if name not in (".", "/") else ["lint", "a"]
        yield ["dir", name] if name != "/" else ["dir", "a"]
    yield everything + [b for b in bad if b not in (".", "/")]
    yield ["lint", *everything, *(b for b in bad if b not in (".", "/"))]
    for root in (".", "./", "a", "a/", "a//", "a/b/..", "random", "ties", "zero", "empty_dir", "names", "exts",
                 "lines", "entropy", "linkdir", "linkdir/", "nolist", "nostat", "locked", "a\\", "a/\\/",
                 b"dir_\xe2\x82", "\u65e5\u672c"):
        for extra in ([], ["--max-tokens", "0"], ["--max-tokens", "1"], ["--max-tokens", "60"]):
            yield ["dir", root, *extra]
            yield ["dir", root, "--top", "1000000", *extra]
            yield ["dir", root, "--top", "3", *extra]
            yield ["lint", root, *extra]
            yield ["lint", root, "--threshold", "0", "--budget", "10", *extra]
            yield ["lint", root, "--threshold", "-1", *extra]
    for root in (repo_copy, REPO if not repo_copy else None):
        if root:
            for mode in ("dir", "lint"):
                yield [mode, root]
                yield [mode, root, "--max-tokens", "0"]
            yield ["dir", root, "--max-tokens", "0", "--top", "100000"]
    big = "9" * 30
    for n in ("0", "1", "5", "7", "50", big, " 12 ", "1_0", "+3", "-0", "007", "1__0", "_1", "", "x", "1.5", "-1",
              "-" + big, "0x10", "it's", 'q"', "a\\b", "\x7f", "\u00e9", b"\xff", "9" * 4300, "9" * 4301):
        for opt in ("--max-tokens", "--top", "--budget", "--threshold"):
            for mode, path in (("lint", "exts"), ("dir", "a"), (None, "plain.txt")):
                head = [mode] if mode else []
                yield [*head, path, opt, n]
                yield [*head, path, os.fsencode(opt) + b"=" + os.fsencode(n)]


WORDS = ["plain.txt", "a", "one.txt", "missing", "", "-", "--", "-5", "-5.5", "-.5", "-5.", "-x", "-x y", "-h",
         "-hh", "-hx", "-h=", "-h=1", "-hh=1", "-h-", "-hh-", "--he", "--help=1", "--version", "--vers", "--version=x",
         "--ver=", "--max-tokens", "--max", "--max=3", "--max-tokens=", "--m", "9", "0", "--t", "--to", "--tok",
         "--tokenizer", "--tokenizer=auto", "--tok=heuristic", "--tokenizer=bad", "--tokenizer=tiktoken", "auto",
         "--top", "--top=2", "--th", "--threshold=-3", "--threshold", "--b", "--budget=5", "--bud", "--nope",
         "--nope=1", "--=x", "-=", "---", "--max-tokens x", "dir", "lint", "\u00e9", b"-\xff", b"--\xff=1", "a b"]


def fuzz_cases(rng, count):
    for _ in range(count):
        mode = rng.choice([[], ["dir"], ["lint"]])
        yield mode + [rng.choice(WORDS) for _ in range(rng.randrange(0, 6))]


STDIN = [b"", b"x" * 37, b"a\0b", b"\xff\xfe" * 100, b"\x01" * 10, b"a\r\nb\r\n" * 99, b"a" * 8192 + b"\0" * 50000,
         b"line\n" * 200000]


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    binary = os.path.abspath(sys.argv[1])
    repo_copy = os.path.abspath(sys.argv[2]) if len(sys.argv) > 2 else None
    rng = random.Random(SEED)
    env = {k: v for k, v in os.environ.items() if k not in ("COLUMNS", "TOKQ_TOKENIZER")}
    python = [sys.executable, TOOL]

    with tempfile.TemporaryDirectory() as tmp:
        build_corpus(tmp, rng)

        def once(prefix, argv, data=b"", extra=None):
            done = subprocess.run(prefix + [os.fsencode(a) for a in argv], input=data, cwd=tmp,
                                  capture_output=True, env={**env, **(extra or {})}, timeout=120)
            return done.returncode, done.stdout, done.stderr

        def compare(case):
            argv, data, extra = case
            return case, once(python, argv, data, extra), once([binary], argv, data, extra)

        cases = [(c, b"", None) for c in fixed_cases(repo_copy)]
        groups = {"fixed": len(cases)}
        cases += [(argv, data, None) for data in STDIN
                  for argv in (["-"], ["-", "-", "one.txt"], ["--max-tokens", "1", "-", "--version"])]
        cases += [(["plain.txt"], b"", {"TOKQ_TOKENIZER": v}) for v in ("heuristic", "tiktoken", "junk", "")]
        cases += [(["dir", "nope"], b"", {"TOKQ_TOKENIZER": "tiktoken"}), (["dir", "a"], b"", {"TOKQ_TOKENIZER": "tiktoken"})]
        cases += [(argv, b"", {"LC_ALL": "C"}) for argv in (["dir", "."], ["lint", "."], [b"raw_\xff\xfe.txt"], ["nop\u00e9"])]
        groups["stdin and environment"] = len(cases) - groups["fixed"]
        cases += [(c, b"from stdin", None) for c in fuzz_cases(rng, 4000)]
        groups["random command lines"] = 4000

        differ = []
        with ThreadPoolExecutor(max_workers=os.cpu_count()) as pool:
            for case, want, got in pool.map(compare, cases):
                if want != got:
                    differ.append(case)
                    if len(differ) <= 12:
                        print("DIFFERS %r" % (case[0],))
                        for label, a, b in zip(("exit", "stdout", "stderr"), want, got):
                            if a != b:
                                print("  %s python: %.400r\n  %s blood:  %.400r" % (label, a, label, b))
        for name, n in groups.items():
            print("%-24s %5d cases" % (name, n))
        print("%d cases, %d differ" % (len(cases), len(differ)))

        print("\nknown differences:")
        known = [
            ("help is not re-wrapped to COLUMNS", (["--help"], b"", {"COLUMNS": "60"})),
            ("non-ASCII digits are refused", (["plain.txt", "--max-tokens", "\u0663"], b"", None)),
            ("non-ASCII whitespace around a number is refused", (["plain.txt", "--max-tokens", "\u00a05"], b"", None)),
            ("unassigned code points print raw in errors", (["plain.txt", "--max-tokens", "\u0378"], b"", None)),
        ]
        for label, case in known:
            _, want, got = compare(case)
            print("  %-50s %s (exit %d / %d)" % (label, "differs" if want != got else "SAME", want[0], got[0]))
        for prefix, label in ((python, "python"), ([binary], "blood")):
            with open("/dev/full", "wb") as full:
                done = subprocess.run([*prefix, "plain.txt"], cwd=tmp, stdout=full, stderr=subprocess.PIPE, env=env)
            print("  stdout to /dev/full, %-6s exit %d, stderr %r" % (label + ":", done.returncode, done.stderr[:160]))

        for name in ("nolist", "nostat"):
            os.chmod(os.path.join(tmp, name), 0o755)
    sys.exit(1 if differ else 0)


if __name__ == "__main__":
    main()
