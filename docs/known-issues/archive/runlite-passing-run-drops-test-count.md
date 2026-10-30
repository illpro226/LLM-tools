# ISS — a passing pytest run under runlite says nothing about how many tests ran

Status: open
Opened: 2026-10-29
Fixed: —
Severity: papercut (dogfooding friction)

## What broke

AGENTS.md "Done means" asks for a test run, and `STATUS.md` holds the test
count. Wrapping the suite in runlite (as the guard hook urges) drops the one
line that carries the count:

```
cd tools/runlite && runlite -- python -m pytest -q -p no:cacheprovider
# runlite: exit 0 in 3.77s (pytest) no problems [log 655 B]

cd tools/runlite && python -m pytest -q -p no:cacheprovider | tail -1
96 passed, 1 warning in 1.23s
```

The audit had to re-run all three suites without runlite to check the
`STATUS.md` counts. That is the round trip runlite exists to save.

Expected: on exit 0, the pytest (and go/cargo/jest) extractors keep the
runner's one-line summary (`96 passed, 1 warning`) in the header or as one
line. It costs about 10 tokens.

## Why

On exit 0 the report is just the header, and the tail shrinks to nothing
for recognised runners.

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: the header now carries the runner tally on every exit (`(pytest) no problems — 116 passed, 1 warning [log 656 B]`) for pytest, go test, cargo and jest/vitest; runlite v0.7.6
