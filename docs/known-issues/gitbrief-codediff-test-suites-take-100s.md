# ISS — gitbrief and codediff test suites take ~95 s and ~115 s

Status: open
Severity: papercut (test smell)
Opened: 2026-10-29
Fixed: —

## What broke

```
$ cd tools/gitbrief && python -m pytest -q --durations=4
3.60s setup    tests/test_gitbrief.py::test_every_mode_is_read_only
2.91s setup    tests/test_gitbrief.py::test_default_view_announces_dropped_file_lists
2.90s setup    tests/test_gitbrief.py::test_log_grep
2.83s setup    tests/test_gitbrief.py::test_log_author
48 passed, 1 warning in 93.85s

$ cd tools/codediff && python -m pytest -q --durations=4
42.88s call     tests/test_codediff.py::test_unanalyzed_list_is_capped_on_reduced_rungs
3.33s call     tests/test_codediff.py::test_ref_range_staged_same_model
…
74 passed, 1 warning in 114.18s
```

Measured on Windows 11. Together that is over three minutes of
`scripts/test_all.py`, which slows the "own pytest suite passed" bar in
AGENTS.md and makes agents tempted to skip it.

There are two separate causes:

1. **gitbrief: ~2–3 s of setup per test.** The repo fixtures in
   `tests/conftest.py` are function-scoped (`@pytest.fixture()`), so the
   scripted repo (upstream remote, branches, commits) is rebuilt with
   dozens of `git` spawns for each of the 48 tests. Most tests only read
   it. A session-scoped template repo copied per test, or a read-only
   module-scoped fixture, would cut most of this.
2. **codediff: one test is 38% of the suite.**
   `test_unanalyzed_list_is_capped_on_reduced_rungs` diffs 301 files twice
   (~70 ms per file per run). This is the product slowness in
   `codediff-one-git-show-per-file-side-is-slow.md` showing up in the
   suite, so it is a real signal rather than only a test problem. Fixing
   the blob reader should fix the test.

## Why

See above. Cause 1 was verified from fixture scope and `--durations`.
Cause 2 was verified from timing; the per-spawn attribution comes from
code reading.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).
