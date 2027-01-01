# Results: tokq in Blood against tokq in Python

Measured 2026-12-31 with Blood 0.0.29, Python 3.12.3 (Linux) and 3.14.3 (Windows),
on a 16-thread Windows 11 PC with Ubuntu 24.04 under WSL 2.

**Update, same day:** tokq v0.2.2 now has the faster binary check, so the `python*`
columns below are roughly today's tokq, and the `python` columns are v0.2.1.

## Recommendation

**Don't port tokq.** On Linux the Blood binary is 6 to 41 times faster and its output
is the same. On Windows, where this suite is used from, it has to start through
`wsl.exe`, and there it is slower than Python in every case: about 1.5 times for one
file and 3 to 5 times for a folder.

Most of Python's avoidable time in `dir` is one loop. Replacing it with a built-in
`bytes` method made `dir` on a 12,000-file tree 5.5 times faster on Linux, and cuts
`dir .` on this repo by a quarter on Windows, without a new language.

Blood would be worth another look if the suite were mainly used on Linux, where
saving 25 ms or more on every call adds up, or once its Windows support is stable. A
native Windows build was not tried. Blood is also pre-alpha with no backward
compatibility, so a port would need upkeep with each release.

## Speed on Linux

Median of 30 runs each, interleaved, after 3 warm-ups, on a Linux filesystem. Times
include process start. Outputs were checked to be identical first. `python*` is
tokq.py with only its binary check changed (the change v0.2.2 made).

| Case | python ms (IQR) | python* ms (IQR) | blood ms (IQR) | blood vs python | blood vs python* |
|---|---:|---:|---:|---:|---:|
| startup (`--help`) | 25.6 (0.5) | 26.9 (0.7) | 0.62 (0.03) | 41x | 43x |
| one 5 KB file | 25.2 (2.5) | 25.7 (1.5) | 0.65 (0.06) | 39x | 39x |
| one 50 MB file | 24.4 (0.5) | 25.5 (0.9) | 0.64 (0.04) | 38x | 40x |
| stdin, 5 KB | 24.7 (3.0) | 25.8 (4.6) | 0.65 (0.06) | 38x | 40x |
| stdin, 50 MB | 42.7 (7.1) | 43.3 (1.3) | 6.99 (0.62) | 6x | 6x |
| `dir`, this repo (479 files) | 76.3 (2.8) | 41.2 (1.9) | 3.55 (0.16) | 22x | 12x |
| `dir`, 12,000 files (70 MB) | 2085 (24) | 376 (8) | 83.2 (2.4) | 25x | 4.5x |
| `lint`, one 50 MB file | 26.8 (0.6) | 27.8 (0.5) | 0.73 (0.06) | 37x | 38x |
| `lint`, this repo | 139.6 (4.9) | 104.1 (2.1) | 5.91 (0.14) | 24x | 18x |
| `lint`, 12,000 files | 4376 (577) | 2630 (387) | 151 (18) | 29x | 17x |

For scale, `/bin/true` takes 0.41 ms and `python3 -c pass` takes 13.4 ms.

A 50 MB file costs the same as a 5 KB one in both programs, because the bytes/3.7
estimate needs only the file's size and its first 8 KB (64 KB for `lint`).

| | Python | Blood |
|---|---:|---:|
| Peak memory, small cases | 13 MB | 2 MB |
| Peak memory, `dir` on 12,000 files | 18 MB | 4 MB |
| Peak memory, 50 MB on stdin | 63 MB | 2 MB |
| Program size | 18 KB script, needs Python | 282 KB binary, needs only libc |
| Build time | none | 3 to 5 s from clean; about 10 s the first time Blood builds anything |

## Speed on Windows

Median of 20 runs on this repo at its Windows path, with WSL already running:

| Case | Windows python ms (IQR) | Windows python* ms (IQR) | `wsl.exe` + blood ms (IQR) |
|---|---:|---:|---:|
| startup (`--version`) | 94 (4) | 94 (2) | 137 (11) |
| one small file | 93 (2) | 93 (3) | 139 (8) |
| `dir .` | 254 (3) | 189 (2) | 1222 (10) |
| `lint .` | 395 (5) | 332 (5) | 1242 (29) |

Starting anything through `wsl.exe` costs about 140 ms. The rest is WSL reading the
Windows drive: the same work takes 4 to 6 ms on a Linux filesystem. If WSL isn't
running yet, the first call also has to boot it; that wasn't measured.

## What comes from the algorithm, not the language

- **The binary check.** In v0.2.1 `_looks_binary` ran a Python generator over up to
  8 KB of every file. It was about 80% of `dir` on the large tree and 40% of `lint`.
  `bytes.translate` gives the same answer in C.
- **Reading stdin.** Python reads all of stdin into memory and then uses its length
  and first 8 KB. The port counts as it reads, which explains the memory gap and some
  of the time. Python could do that too.
- **Repeated file calls.** Python asks for each file's size twice in `dir`, works out
  each relative path from scratch, and opens each file twice in `lint`. The port does
  each once. This is a smaller part, not measured separately.

What is left is the language: interpreter start (25 ms against 0.6 ms) and the entropy
loop in `lint`, where no faster pure-Python version was found.

## Same behaviour?

| Check | Passed | Failed | Not applicable |
|---|---:|---:|---:|
| tokq's 41 tests (v0.2.2), Python tool | 40 | 0 | 1 (tiktoken not installed) |
| the same tests, unedited, Blood binary | 37 | 0 | 4 |
| command-line versions of those tests (`test_binary.py`) | 6 | 0 | 0 |
| unit tests inside the port (`blood test`) | 8 | 0 | 0 |
| byte comparison (`compare.py`) | 5,396 | 0 | 0 |

The four that can't apply to a binary:

- `test_tiktoken_real_counts`: the port has no tiktoken. Nothing replaces it;
  `test_tiktoken_request_is_refused` checks the error.
- `test_fallback_startup_under_100ms`: times `tokq.py`. Covered by
  `test_startup_under_100ms`.
- `test_pin_utf8_covers_stderr`: calls `_pin_utf8`. Covered by
  `test_output_is_utf8_in_any_locale`.
- `test_walk_skips_a_file_that_cannot_be_statted`: calls `_walk`. Covered by a test of
  the same name that uses a real unreadable folder.

`test_fallback_engages_when_tiktoken_unavailable` passes, but means little here: it
blocks a Python import the binary never makes.

The byte comparison checks stdout, stderr and exit code. It covers tokq's fixtures, this
repo, 1,500 random files, 4,000 random command lines, and the edge cases: empty and
binary files, invalid UTF-8 in contents and names, CRLF, missing and unreadable paths,
links, and `--max-tokens` at 0, 1 and other small values.

### Known differences

None of these affects normal use:

- **No tiktoken**, as above. Where tiktoken is installed, Python's counts would differ.
- **Help and usage text is fixed at 80 columns.** Python re-wraps it to the terminal
  or `COLUMNS`.
- **Numbers must be ASCII.** Python's `int()` also takes digits and spaces from other
  scripts.
- **Error messages that quote an argument** print unassigned Unicode characters as they
  are; Python escapes them.
- **If stdout can't be written**, both exit 120, but the message differs.
- **In a terminal**, the port prints stdout after any stderr lines. Python prints its
  header line first. Through a pipe the order is the same.

## What writing Blood was like

- The port is 1,286 lines, including its unit tests, against Python's 487. Most of the extra is what Python
  gives for free: argparse's rules and help text, `int()`, `repr()`, and sorting names
  that aren't valid UTF-8.
- The bundled guide and signature search were enough to work from, and the standard
  library had what was needed, including raw-byte paths and directory reading.
- The compiler refused three things on the way to the first build: short module names
  (every reference needs its full path), a test named like a function, and a list it
  read as a fixed-size array. None was about ownership. The linter then flagged some
  risky string handling, which was rewritten.
- The first binary that built already matched Python in every comparison.
- Reading paths as raw bytes went through `std.os`, which needs `ffi: Ffi {}` in
  `package.blood`.
