# runlite Changelog

- 2026-10-29: v0.7.6 — **a passing test run said nothing about how many
  tests ran.** The header now carries the runner's own tally on every exit:
  `(pytest) no problems — 116 passed, 1 warning [log 656 B]`. pytest's last
  `N passed, … in Xs` line, cargo's `test result:` lines summed, jest's
  `Tests:` / vitest's `Tests` line, and a `N packages ok` count for go test.
  Other extractors add nothing. **A negative `--max-tokens` ran as a tiny
  budget**; both parsers now refuse it (exit 125, `must be >= 0`), as sgrep
  and repomap do. 11 new tests (116 total).
- 2026-10-29: v0.7.5 — usage errors exit 125, not argparse's 2. `runlite
  --max-tokens abc -- …`, an unknown flag and `runlite trace --bogus` all
  exited 2, which a caller cannot tell apart from a wrapped command that
  exited 2 (ADR-003 reserves 125 for runlite's own failures). Both parsers
  now override `error()`; `--help`/`--version` still exit 0. Known-issue
  runlite-usage-errors-exit-2. 1 new test (105 total).
- 2026-10-29: v0.7.4 — the generic extractor matches error words as whole
  words. On a failing run "error-handling module ... ok", "failover",
  "assertions enabled" and "0 failed, 0 errors" were the problems and the
  real `cp: cannot stat` line sat in the tail. Keywords now need a word
  boundary, skip a `0 `/`no ` prefix (as `_WARNISH` already did), and a
  CamelCase suffix (`TypeError`, `RuntimeException`, `UserWarning`) still
  counts. Trade-off: a keyword fused into a longer lowercase word
  (`errorhandler crashed`) is no longer a problem; it stays in the tail.
  Known-issue runlite-generic-flags-non-errors-on-failing-run. 2 new tests
  (104 total), one pinning 20 real error lines that must still match.
- 2026-10-29: v0.7.3 — repeat folding no longer merges problems from
  different files. The shape key replaced every digit, path digits
  included, so `api/v1/views.py:10: error …` and `api/v2/views.py:10:
  error …` folded into one `(×2 similar)` line and v2 was named nowhere;
  `src/mod{0..499}.py` folded 500 files into one line. Unquoted paths are
  now kept verbatim in the key (the line number still varies), so repeats
  fold per file: the 500-file run reports `20000 problems (500 distinct)`
  and the budget ladder bounds it (8.3 KB). Known-issue
  runlite-fold-merges-errors-from-different-files. 2 new tests (102 total).
- 2026-10-29: v0.7.2 — the log is made plain before parsing: ANSI CSI/OSC
  escapes and other C0/C1 control bytes are stripped from the decoded log
  (and from `trace` input). A red `ERROR:` line printed its ESC bytes into
  the report (INVARIANTS.md § Output: no ANSI), and `pytest --color=yes`
  turned one `FAIL test_a  test_x.py:5` into 9 escape-laden problems
  because the anchored extractor regexes never matched. The coloured run
  now reports exactly like the plain one; `--full-log` keeps the raw
  bytes. STATUS.md's per-file test count is corrected (it said 46 where
  there were 47). Known-issues runlite-ansi-and-control-bytes-pass-through,
  runlite-colored-output-defeats-extractors, runlite-status-test-count-drift.
  4 new tests (100 total).
- 2026-10-21: v0.7.1 — on Windows, a `.sh` file or `#!` sh/bash script as
  argv[0] now runs through Git Bash's `bash.exe` instead of failing with
  WinError 193 (known-issue runlite-cannot-run-sh-scripts-on-windows).
  1 new test (96 total).
- 2026-10-09: v0.7.0 — repeats collapse. v0.6.0's default budget
  capped the 3,000-warning run at ~2,000 tokens, but those tokens were
  still 230 copies of one fact. Problems that differ only in numbers or
  quoted values now fold into the first, `(×3000 similar)`, and the
  header says `3000 problems (1 distinct)`; the same run prints 3 lines
  (~170 bytes, from 8,220). The generic tail drops lines that repeat a
  listed problem. `trace` folds repeated tracebacks the same way
  (`50 traces (1 distinct)`, `(×50 similar)`), where it printed one
  identical summary line per repeat. On exit 0 the generic tail is the
  last 3 lines, not 20: the language extractors print none on a pass.
  The budget ladder still governs distinct problems; its tests now use
  distinct ones. 4 new tests (95 total).
- 2026-10-09: v0.6.0 — fixes for four known issues from the 2026-10-08
  review, each pinned by a test that fails on v0.5.0.
  **The default was unbounded, and a report could outgrow its log.** 3,000
  warning lines and exit 1 made a 104,702-byte report from a 103,890-byte
  log. `--max-tokens` now defaults to 2000 for both the runner and `trace`
  (docs/decisions/0011); the same run prints 8,220 bytes. `0` is still
  unbounded.
  **`trace` chained unrelated Java and Node errors**, the second labeled
  "caused by" the first. Python got this fix in v0.5.0; Java now chains
  only on `Caused by:`/`Suppressed:` and Node only on `[cause]:`. Node's
  real cause format also needed the ` {` ending a frame line and the
  `... N lines matching cause stack trace ...` elision.
  **Exception groups were "no recognized stack trace".** Every line of
  an `ExceptionGroup` traceback sits behind a `| ` border. Groups now
  parse, nested ones included, with each sub-exception a section of kind
  `in group`. A never-raised member (only its exception line) is kept.
  **The generic extractor reported problems on a passing run**:
  `0 errors` and `error handling` were "2 problems" under exit 0. On exit
  0 it now reports no problems and a count of lines mentioning a warning.
  9 new tests (91 total).
- 2026-09-24: v0.5.0 — fixes from a suite review, each pinned by a test
  that fails on v0.4.0.
  **`trace` invented causal chains.** Every Python traceback in the input
  folded into one trace: two unrelated errors minutes apart in a service
  log came out reversed, the later one presented as `raised` and the
  earlier as its chained predecessor. Python only chains blocks across a
  `During handling of…` / `direct cause` marker; without one, each block
  is now its own trace, in log order.
  **An explicit `--max-tokens` did not hold.** ADR-004's one-line-per-
  problem rung is O(problems): 300 generic warnings printed 300 lines (304
  with the header) against `--max-tokens 100`, and the generic extractor's
  log tail vanished unannounced. ADR-006 adds a last rung that cuts the
  list and counts the rest, announces a dropped tail, and bounds `trace`'s
  summary floor the same way. A count line never replaces a single line.
  **An unwritable `--full-log` lost the report.** The write raised after
  the command had already run: a traceback, exit 1 instead of the
  command's code, and no report. It now warns on stderr, notes
  `# raw log: NOT written to PATH (reason)` in the header, and carries on.
  Also: a generic one-liner no longer repeats the `path:line` its own text
  already contains; `--version` reported 0.3.0 since v0.4.0 shipped.
  6 new tests (82 total).
- 2026-08-07: v0.4.0 — `runlite trace [FILE]` (or stdin) distills a stack
  trace runlite did not produce: one that arrived from a log file, CI, a
  service, a paste. Python, Java/JVM, Node, Go and Rust, parsed to the
  exception plus the frames that are this project's code, with runs of
  library frames collapsed to `… 4 site-packages frames`. Two
  normalizations make the output readable without knowing the language:
  frames are always innermost-first, and chained exceptions
  (`Caused by:`, `During handling of…`) are always propagated-first —
  Python needs both reversed. Keeping the innermost frame unconditionally
  turned out to be wrong for Rust and Go, whose frame 0 is always unwind
  machinery (`rust_begin_unwind`, `runtime.gopanic`), so the ends are kept
  only when no frame is project code at all. Exits 0 when it distilled a
  trace, 1 when the input held none (never silently), 125 on its own
  failure. Unbounded by default like the rest of runlite (ADR 0005);
  `--max-tokens` ladders trace-#1-full → per-section frame caps → a
  summary line per trace, every rung naming the flag and keeping at least
  one `path:line` per exception. `--all-frames` opts out of collapsing.
  40 new tests in `tests/test_runlite_trace.py` (76 total). See ADR-005.
- 2026-08-06: v0.3.0 — the header reports the size of the log the report
  stands in for: `# runlite: exit 1 in 12.4s (pytest) 3 problems
  [log 128431 B]`. Two reasons, one for each reader. For the caller, a
  four-line report over a 400 KB log is a different claim than the same
  four lines over 900 B — the figure says how much was suppressed rather
  than absent. For the savings hook, it is the only honest baseline
  available: runlite already buffers the whole log, so the number is exact
  rather than estimated, and the alternative (re-running the build to
  measure it) is slow, side-effecting and not even deterministic. runlite
  had logged 180 calls with no credited savings at all before this.
  `render()` omits the field when the size was not measured, so an
  unmeasured run never prints as an empty log. 2 new tests (36 total).
- 2026-08-06: v0.2.0 — a run that exited 0 never reports failure-shaped
  findings, and a `next build` extractor. `next build` ends every
  successful build with a route-type legend (`●  (SSG) …`) that trips the
  jest/vitest bullet fingerprint, so three green builds in a row reported
  `exit 0 … 1 problem / FAIL (SSG)` — a headline and a body saying opposite
  things, with the body the one a reader believes. Two guards, because
  either alone leaves the class open: the new extractor claims Next.js logs
  before jest/vitest sees them (and still surfaces real `Failed to
  compile.` / `Type error:` blocks, with the path Next prints on the line
  above), and `render` now drops `FAIL`-titled problems on a zero exit,
  naming the misfiring extractor rather than hiding it. 4 new tests
  (34 total). Closes
  docs/known-issues/archive/runlite-next-build-legend-read-as-failure.md.
- 2026-07-31: stderr pinned to UTF-8 at entry alongside stdout. Error messages
  carry the same non-ASCII punctuation as normal output (em dashes,
  ellipses, arrows); on a cp1252 console they reached the caller as
  invalid UTF-8 bytes. stdout was already pinned, but always after the
  error path had already printed.
- 2026-07-27: v0.1.3 — stdout pinned to UTF-8 so log symbols (✕, ●, ⎯)
  survive a cp1252 console instead of degrading to `?`.
- 2026-07-19: v0.1.2 — a failing run whose extractor parses nothing (e.g.
  `pytest` selected by command name but the framework itself missing) now
  falls back to the generic extractor so the log tail always appears, and
  the header says "no findings (see log tail)" instead of "no problems"
  on nonzero exits (fixes known-issue
  `runlite-pytest-extractor-swallows-missing-module`). 29 tests.

- 2026-07-17: v0.1.1 — Windows: resolve the wrapped command's argv[0]
  through `shutil.which` (PATHEXT-aware) before spawning, so `.cmd`/`.bat`
  shims like `npx`/`tsc` launch instead of exiting 127; detection and the
  not-found message keep the command as typed (fixes known-issue
  `runlite-npx-not-found-windows`). 27 tests.

- 2026-07-07: v0.1.0 — initial implementation: runner with exit-code
  passthrough, extractor registry (pytest, jest/vitest, go test, cargo, tsc,
  eslint, gcc/clang, generic fallback), `--max-tokens` budget rule,
  `--full-log` raw-log export; 25 fixture-based tests.
- 2026-07-06: Added initial documentation scaffold.
