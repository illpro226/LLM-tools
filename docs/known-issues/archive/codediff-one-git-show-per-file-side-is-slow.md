# ISS — codediff spawns one `git show` per file side: a 1500-file diff takes ~3.5 minutes

Status: resolved
Severity: bug (performance; looks like a hang)
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

A branch that touches 1500 small Python files (20 two-line defs each,
about 12 edited per file plus one added def):

```
$ time codediff --no-update main..feat
codediff: feat vs main (1500 files)

API changes: 1500 (collapsed for --max-tokens)

Behavior changes: 18000 (collapsed for --max-tokens)
…
real 217.78      # also 212.75 with --max-tokens 50, 203.87 with --max-tokens 1

$ time gitbrief pr main          # same repo, same diff, also extracts symbols
real 6.26
```

Windows 11, git for Windows. Nothing is printed until the end, so for 3+
minutes it looks like a hang. A budget does not help: the analysis runs
in full before the ladder is applied. Mass renames, a formatter run, or
a vendored-directory bump all reach this size.

Expected: on the same order as `gitbrief pr` (seconds). gitbrief made
the same move in v0.4.x: "`pr` reads blobs through one
`git cat-file --batch` … (~10x faster than a `git show` + `git diff`
per file)".

## Why

The blob reader (codediff.py ~line 286) calls `_git("show", "REV:path")`
once per side per file, which is 3000 process spawns here. Process
creation on Windows costs tens of milliseconds, so the spawns dominate.
Verified only by reading the code and by the timing above, not profiled.
There may be further per-file cost in repoindex extraction.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: all before/after blobs are read through one `git cat-file --batch` (paths holding a newline fall back to `git show`); the 1500-file repro went from 231.9 s to 10.4 s (`--max-tokens 50`: 10.5 s; `gitbrief pr` 6.1 s) with byte-identical output; regression test `test_blob_reads_are_batched_not_one_spawn_per_file`, codediff v0.6.9.
