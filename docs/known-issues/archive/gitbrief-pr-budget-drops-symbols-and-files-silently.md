# ISS — gitbrief pr drops the symbol list and file list without saying so

Status: resolved
Severity: invariant violation (INVARIANTS.md "Degradation is announced")
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

On a branch with 1500 changed files and 301 commits, the default
`pr` output (budget 2000) is:

```
$ gitbrief pr main
pr vs main (merge-base 72c6417)

commits (301):
  4a356bb commit number 300 with a fairly long subject line to grow output (t)
  a7f4338 commit number 299 …
  9a08497 commit number 298 …
  (… 298 more)

diffstat (1500 files, +21000 -18000):
```

The `changed symbols` section and the per-file list are gone and nothing
says so. `--max-tokens` is never named. Compare the default view, which
prints `(file lists and last commits dropped for --max-tokens 1)`, and
`hunks`, which prints `(… N more files, …, for --max-tokens N)`. A reader
of `pr` sees no "changed symbols" line and can take that to mean none
were found. Python changes were in fact made in every file.

Repro: make 1500 `.py` files with a few defs each, commit on `main`,
branch, edit every file and add a def, commit, then run `gitbrief pr main`.

Expected: each rung that drops the symbols, the file list or commits
appends a `(… dropped for --max-tokens N)` line.

## Why

`view_pr`'s `render(n_commits, per_file, with_symbols)` emits nothing for
the parts that are switched off, and the `(… N more)` commit line does not
name the budget. The ladder in `fit([...])` therefore degrades silently.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: every `pr` rung that cuts commits, the file list or symbols appends one `(… dropped for --max-tokens N)` line with counts; gitbrief v0.4.3
