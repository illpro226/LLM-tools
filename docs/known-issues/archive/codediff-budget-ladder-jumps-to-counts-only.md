# ISS — codediff's default budget collapses a large diff straight to section counts

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

Same 1500-file diff as `codediff-one-git-show-per-file-side-is-slow.md`.
With the default `--max-tokens 3000` (~12 000 bytes), the output is 429
bytes:

```
$ codediff --no-update main..feat
codediff: feat vs main (1500 files)

API changes: 1500 (collapsed for --max-tokens)

Behavior changes: 18000 (collapsed for --max-tokens)

Risk flags (2)
  public API surface touched (1500 changes)          f0000.py:41
  large behavior delta (18000 changes, threshold 5)  f0000.py:3
note: no .repoindex index; test-coverage flags unavailable (run `repoindex build`)
(reduced for --max-tokens: per-section counts only)
```

`--max-tokens 50` and `--max-tokens 1` produce the identical 429 bytes.
About 3% of the default budget is used, and the reader gets no `path:line`
for any API change. A head of each section, such as the first ~100 API
entries with `(… N more)`, would fit many times over. The degradation is
announced, so this is not an invariant violation, but the ladder skips
the useful middle rungs.

Expected: before the counts-only rung, a rung that keeps the first K
entries per section with a `(… N more)` tail, with K picked to fit.
`gitbrief hunks` does this at its floor.

## Why

The text renderer's `fit([...])` (codediff.py ~line 1172) has four rungs:
full; mechanical collapsed to a count; behavior details dropped; counts
only. Every rung before the last still lists every API and behavior
entry, so at 19 500 entries all three are over budget, and the next step
is counts only. No rung keeps a bounded head of each section.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: a rung before counts-only keeps the largest per-section head that fits with a `(… N more)` tail (1500-file range at the default budget: ~12 KB, first 378 API entries with path:line, was 429 bytes of counts), codediff v0.7.0.
