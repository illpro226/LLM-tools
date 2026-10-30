# ISS — gitbrief log and pr budget ladders drop far more than the budget needs

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

With the default budget of 2000 tokens (~8000 bytes), a 302-commit
history collapses to a single line:

```
$ gitbrief log -n 1000
4a356bb commit number 300 with a fairly long subject line to grow output (t)
(… 301 more commits elided for --max-tokens)
$ gitbrief log -n 1000 | wc -c
126
```

About 100 of those 80-byte lines would fit. `pr` shows the same kind of
drop: its commit list goes from all commits straight to 3
(`render(min(3, n), …)`), using 350 bytes of an 8000-byte budget (see
also `gitbrief-pr-budget-drops-symbols-and-files-silently.md`).

Expected: the list is cut to the largest prefix that fits. `hunks`
already does this at its floor ("keeps the head of the per-file list and
totals the rest").

## Why

`view_log` offers three whole levels only: `len(commits)`,
`len(commits) // 2` and `1`. When half the list is still too big, the next
level is one commit. `view_pr` has a fixed 3-commit rung. Neither searches
for the largest count that fits.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: `log` and `pr` binary-search the largest commit prefix that fits (302-commit log at the default budget: 88 commits, ~8 KB, was 1 commit, 126 bytes), gitbrief v0.5.0.
