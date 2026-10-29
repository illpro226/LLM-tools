# ISS — sgrep --counts-only drops rows under the budget without saying so

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: invariant violation (degradation is announced)

## What broke

```
$ mkdir wide; for i in $(seq 1 300); do echo "needle $i" > wide/f$i.txt; done
$ sgrep needle wide --counts-only --max-tokens 40
1  wide/f1.txt
1  wide/f10.txt
1  wide/f100.txt
1  wide/f101.txt
1  wide/f102.txt
1  wide/f103.txt
1  wide/f104.txt
total: 300 matches in 300 files
```

293 rows are gone. There is no `(+N more files …)` marker and nothing names
`--max-tokens`. The `total:` line is the only hint, and it reads as a summary
of the rows above it. `--files-only` and the digest both print
`(+N more files with M matches)` in the same situation.

Expected: the same `_dropped_files_note` the other modes get, or a
`(… N files dropped for --max-tokens 40)` line.

## Why

In `render()` (`tools/sgrep/sgrep.py:284-290`) the `counts_only` branch
returns before `_dropped_files_note` is appended. `apply_budget`'s file
binary search then picks the shorter list, and nothing marks it.

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: counts-only render appends the (+N more files with M matches) marker before the total, sgrep v0.8.0
