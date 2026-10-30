# ISS — sgrep accepts a negative --max-tokens and prints a one-row stub

Status: open
Opened: 2026-10-29
Fixed: —
Severity: papercut

## What broke

```
$ sgrep alpha src/a.py --max-tokens -5; echo "exit $?"
2  src/a.py
(… 1 more lines elided for --max-tokens -5)
exit 0
```

A negative budget is never met, so the ladder runs down to row truncation.
The output is counts mode with only the first row, and the exit code is
success. repomap treats the same input the opposite way (`max(0, N)`, so
negative means unbounded); see `repomap-negative-max-tokens-means-unbounded.md`.

Expected: argparse rejects N < 0 (`--max-tokens must be >= 0`), with exit 2.

## Why

`--max-tokens` is `type=int` with no range check (`tools/sgrep/sgrep.py:469`).

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: argparse refuses N < 0 with exit 2 (`must be >= 0 (0 = unbounded)`), matching repomap; sgrep v0.8.1
