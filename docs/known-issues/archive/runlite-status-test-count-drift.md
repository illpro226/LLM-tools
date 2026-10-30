# ISS — runlite STATUS.md per-file test counts do not add up

Status: open
Opened: 2026-10-29
Fixed: —
Severity: doc drift

## What broke

`tools/runlite/STATUS.md` says `tests/test_runlite.py (46)` and
`tests/test_runlite_trace.py (49)`, then "96 total". 46 + 49 = 95.

```
cd tools/runlite && python -m pytest -q --collect-only -p no:cacheprovider | sed 's/::.*//' | sort | uniq -c
     47 tests/test_runlite.py
     49 tests/test_runlite_trace.py
```

Expected: `test_runlite.py (47)`. The total of 96 is right.

## Why

A test was added without bumping the per-file figure.

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: STATUS.md per-file counts corrected and re-derived from pytest --collect-only (51 + 49 = 100), runlite v0.7.2
