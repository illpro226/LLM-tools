# tokq in Blood (experiment)

A port of [`tools/tokq/tokq.py`](../../tools/tokq/tokq.py) v0.2.1 to
[Blood](https://github.com/anomalyco/blood), made to see whether it performs
better. It is not a suite tool: nothing here is on PATH, and `tools/tokq/` is
unchanged and stays the real one. Results: [RESULTS.md](RESULTS.md).

It covers all three modes (meter with files and stdin, `dir`, `lint`) with every
option, exit code, message and help text. It leaves out **tiktoken**: only the
bytes/3.7 estimator is here, and `--tokenizer tiktoken` exits 1 with the message
the Python tool gives when tiktoken isn't installed.

## Build and run

Needs Linux on x86-64 with AVX2 (WSL is fine), Blood 0.0.29 and Clang 16 or newer
on PATH. Blood is pre-alpha with no backward compatibility, so a later version may
refuse this code.

```sh
cd experiments/tokq-blood
blood test
blood build --release -o tokq
./tokq dir ../..
```

`blood` keeps its cache in `.blood/`; that folder and the `tokq` binary are
git-ignored.

## Check it against the Python tool

From the repo root, in Linux, with pytest installed:

```sh
export TOKQ_BIN=$PWD/experiments/tokq-blood/tokq

# tokq's own tests, unedited, run against the binary
PYTHONPATH=experiments/tokq-blood/tests python3 -m pytest -p tokq_shim -rs tools/tokq/tests/test_tokq.py
# command-line versions of the tests that call Python internals
python3 -m pytest experiments/tokq-blood/tests/test_binary.py
# stdout, stderr and exit code, byte for byte
python3 experiments/tokq-blood/tests/compare.py "$TOKQ_BIN"
```

## Benchmark

```sh
# Linux: keep the work directory off /mnt
python3 experiments/tokq-blood/bench/bench.py "$TOKQ_BIN" --runs 30
```

`bench/bench_windows.py` runs on Windows and compares Windows Python with the
binary started through `wsl.exe`.

## Layout

| File | Holds |
|---|---|
| `src/main.blood` | the three modes and output capping |
| `src/args.blood` | argparse's rules, usage and help text |
| `src/files.blood` | the walk, the probe read, the estimate |
| `src/lint.blood` | the lint rules |
| `src/pytext.blood` | Python's `int()`, `repr()` and undecodable-name rules |
| `tests/` | the pytest shim, binary-only tests, the byte comparison |
| `bench/` | both benchmarks; `whatif_tokq.py` is Python with a faster binary check |
