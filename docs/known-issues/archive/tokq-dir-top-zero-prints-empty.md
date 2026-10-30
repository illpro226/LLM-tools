# ISS — `tokq dir --top 0` says "(empty)" for a non-empty tree; negative `--top` is accepted

Status: open
Opened: 2026-10-29
Fixed: —
Severity: papercut

## What broke

```
tokq dir . --top 0
# estimator: heuristic (bytes/3.7)
# .: 424446 tokens across 417 files
(empty)
(+499 more paths; use --top N)
```

`(empty)` is the marker for a directory with no files (`tokq dir e` on an
empty dir prints the same). Here it contradicts the header and the footer.
`--top -1` is accepted too, and silently lists everything the budget allows
(172 lines on this repo).

Expected: `--top` rejects values below 1 (exit 2), or `0` prints only the
header and the `(+N more paths)` line.

## Why

`--top` is a plain `type=int` with no range check. The `(empty)` marker is
keyed on "no rows printed", not on "no files found".

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: `--top` must be >= 1 (exit 2), and `(empty)` now keys on no files found; tokq v0.2.1
