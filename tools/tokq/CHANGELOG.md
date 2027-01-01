# tokq Changelog

- 2026-12-31: v0.2.2 — faster binary check, same output. Deciding whether a
  file is binary ran a Python loop over up to 8 KB of it, which was about 80%
  of `dir` on a 12,000-file tree. `bytes.translate` now does it: that tree
  went from 2085 to 376 ms on Linux, and `dir .` on this repo from 254 to
  189 ms on Windows (`experiments/tokq-blood/RESULTS.md`). 1 new test pins
  the rule for every byte value and at the 30% limit (41 total).
- 2026-10-29: v0.2.1 — range checks and an honest max line.
  **`lint --budget 0` disabled the gate**, because 0 doubled as "unset". The
  gate is now off only when `--budget` is absent, and `--budget 0` fails any
  non-empty PATH, as the help ("exit nonzero if any PATH exceeds N") and
  ADR-004 say. **`dir --top 0` printed `(empty)` for a non-empty tree**, and
  `--top -1` listed everything. `--top` must be >= 1, and `--budget` and
  `--max-tokens` must be >= 0 (exit 2), as in sgrep, repomap and runlite.
  `(empty)` now keys on "no files found". **`lint` reported the 64 KB sniff
  window as a 10 MB line's "max line 65536 chars"**. It counts bytes, so the
  message now says bytes, and a line cut off by the window reads `max line
  >=65536 bytes; first 64 KB sampled`. 8 new tests (40 total).
- 2026-10-09: v0.2.0 — `--max-tokens` defaults to 2000
  (docs/decisions/0011). Metering 400 files printed 400 rows; now the rows
  past the budget are elided and counted, and the total still prints.
  `--max-tokens 0` restores unbounded output. Small runs are
  byte-identical. 2 new tests (32 total).
- 2026-09-24: v0.1.2 — fixes from a suite review, each pinned by a test
  that fails on v0.1.1. **`--max-tokens` cut the summary.** Output was
  truncated from the end, which is where the total, the finding count and
  the `BUDGET EXCEEDED` lines live: a capped `tokq lint --budget` exited 1
  with no line saying which path was over. Rows are now elided and the
  summary always prints. **`lint` stopped at the first missing path**,
  discarding every finding made before it; it now reports the path on
  stderr, lints the rest, and exits 2. **An unreadable file ended a walk
  in a traceback** (`getsize` in `_walk` was unguarded); it is skipped.
  STATUS had also drifted to v0.1.0 and 24 tests. 5 new tests (30 total).
- 2026-07-31: stderr pinned to UTF-8 at entry alongside stdout. Error messages
  carry the same non-ASCII punctuation as normal output (em dashes,
  ellipses, arrows); on a cp1252 console they reached the caller as
  invalid UTF-8 bytes. stdout was already pinned, but always after the
  error path had already printed.
- 2026-07-27: v0.1.1 — stdout pinned to UTF-8 so non-ASCII paths and lint
  excerpts survive a cp1252 console.
- 2026-07-10: v0.1.1 — `dir` and `lint` output now uses `/` path separators
  on every platform (fixes known-issue
  `tokq-dir-backslash-paths-on-windows`; the Windows-only test failure in
  `test_dir_heaviest_first_with_percentages` is gone).
- 2026-07-07: v0.1.0 — initial implementation: meter (files/stdin), `dir`
  tree, `lint` rules (lockfile, minified, high-entropy, big file/data/dir,
  binary) with cheaper-tool suggestions and `--budget` gate; tiktoken/heuristic
  estimator with labeled output; 24 tests.
- 2026-07-06: Added initial documentation scaffold.
