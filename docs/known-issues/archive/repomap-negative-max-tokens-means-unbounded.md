# ISS — repomap treats a negative --max-tokens as unbounded

Status: open
Opened: 2026-10-29
Fixed: —
Severity: papercut

## What broke

Fixture: 3,000 one-function Python files in a 4-way nested tree.

```
$ repomap big | wc -c                    # default 3000
12379
$ repomap big --max-tokens -1 | wc -c
417225
```

A typo such as `-1` or `-300` turns the cap off silently, which gives ~100k
tokens with no note. sgrep does the opposite with the same input (it prints
a one-row stub); see `sgrep-negative-max-tokens-accepted.md`.

Expected: N < 0 is rejected with exit 2. Only `0` means unbounded, as `--help`
says.

## Why

`main` passes `max(0, args.max_tokens)` as the budget
(`tools/repomap/repomap.py:845`).

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: argparse refuses N < 0 with exit 2 (`must be >= 0 (0 = unbounded)`); suite had no recorded convention (codediff/gitbrief/structo clamp to unbounded, xread/runlite/tokq treat it as a tiny budget), so sgrep, repomap, runlite and tokq now refuse it; repomap v0.6.4
