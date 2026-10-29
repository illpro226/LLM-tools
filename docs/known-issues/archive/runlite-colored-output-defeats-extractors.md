# ISS — coloured output defeats runlite's extractors

Status: open
Opened: 2026-10-29
Fixed: —
Severity: bug

## What broke

The same failing pytest run gives a clean report without colour and noise
with it. Many toolchains force colour through flags or env
(`--color=yes`, `FORCE_COLOR`, `CARGO_TERM_COLOR=always`, CI presets).

```
# test_x.py: test_a asserts helper() == 2 (fails), test_b passes
runlite -- python -m pytest -q -p no:cacheprovider
# runlite: exit 1 in 1.95s (pytest) 1 problem [log 965 B]
FAIL test_a  test_x.py:5
  ...

runlite -- python -m pytest -q --color=yes -p no:cacheprovider
# runlite: exit 1 in 1.95s (pytest) 9 problems [log 1248 B]
================================== FAILURES ===================================
>       [94massert[39;49;00m helper() == [94m2[39;49;00m[90m[39;49;00m
[1m[31mE       assert 1 == 2[0m
...
[31mFAILED[0m test_x.py::[1mtest_a[0m - assert 1 == 2
[31m[31m[1m1 failed[0m, [32m1 passed[0m, [33m1 warning[0m[31m in 0.34s[0m[0m
log tail (last 19 lines, 9 repeating the problems above omitted)
  ...
```

The header still says `(pytest)`, but the body is 9 escape-laden
"problems" and no `FAIL test_a  test_x.py:5`.

Expected: the coloured run gives the same report as the plain run.

## Why

The extractor regexes are anchored (`^FAILED`, `^_{4,}`, `^={4,}`), and
the ESC sequence in front of each line breaks the anchor. The log is never
stripped of ANSI before parsing.

## What changed

Nothing yet. Found in the 2026-10-29 audit. Related:
`runlite-ansi-and-control-bytes-pass-through.md`. One fix (strip CSI
sequences from the decoded log before parsing and printing) would close
both.

Resolved: ANSI is stripped before the extractors run, so a --color=yes pytest run reports exactly like the plain run (regression test runs both), runlite v0.7.2
