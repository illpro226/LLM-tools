# ISS — sgrep's per-file store cap hides distinct matches and context, even at --max-tokens 0

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: bug (and invariant violation: degradation not announced)

## What broke

`parse_stream` keeps at most `MAX_STORED = 200` matches and
`MAX_STORED * 2 = 400` context lines per file (`tools/sgrep/sgrep.py:35,157,159`).
The count keeps going up past the cap, but everything rendered (clusters,
`--no-collapse` rows, `-C` context) comes only from what was stored. All three
symptoms below happen with an unbounded budget, and none of them is announced.

Fixture: 250 near-identical lines, then one distinct line.

```
$ python -c "
for i in range(250): print('alpha = %d' % i)
print('alpha DISTINCT_UNIQUE_LINE')" > many.py

$ sgrep alpha many.py
== many.py (251 matches) ==
many.py:1: alpha = 0
(+250 more similar)
```

1. **A distinct line is hidden and called "similar".** Line 251 is never
   clustered, so the footer says `similar` rather than `1 distinct`. This
   repeats the archived `sgrep-collapse-hides-distinct-json-keys.md` bug
   for any file with more than 200 matches.

2. **`--no-collapse --max-tokens 0` drops rows.**
   ```
   $ sgrep alpha many.py --no-collapse --max-tokens 0 | tail -2
   many.py:200: alpha = 199
   (+51 more)
   ```
   `--help` promises "every match line", and the budget is off. (`--plain`
   is unaffected, because it sets `store_all`.)

3. **`-C` context vanishes for later matches.** Fixture: 150 `hit = N`
   lines, each with 3 pad lines on each side, then `pad before` /
   `hit UNIQUE` / `pad after`.
   ```
   $ sgrep hit ctx.py -C 3 --max-tokens 0
   == ctx.py (151 matches) ==
   1- pad a
   2- pad b
   3- pad c
   ctx.py:4: hit = 0
   5- pad d
   6- pad e
   7- pad f
   ctx.py:1052: hit UNIQUE
   (+149 more similar)
   ```
   `hit UNIQUE` has no context lines, and there is no "context reduced"
   note. With `-C 1` (300 context lines, under the cap), its context shows.

Expected: either keep enough to render what is shown (for example, store one
exemplar per new cluster after the cap, and context for stored matches
only), or announce the cap in the output, for example
`(matches past the first 200 in this file not examined)`.

## Why

The memory cap on stored matches is reasonable. Its output is not marked
as incomplete, and `--no-collapse`, which also prints every row, does not
lift the cap the way `--plain` does.

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: new-cluster exemplars stored past the cap, unexamined matches announced, context kept per stored match, --no-collapse stores all, sgrep v0.8.0
