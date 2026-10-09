# guard-hook denials cost a full-context round trip each — 2.5% of all session cost

Status: open
Opened: 2026-10-09

## What broke

Over 137 sessions (2026-08-23 to 2026-10-09) the guard hook denied 624 calls.
Each one forced a re-issue, which meant 612 extra API calls that re-read the whole context: about
13M input-token equivalents, **2.5% of all session cost**, ~21k per denial
(the average context at denial was ~200k tokens). Measured with
`scripts/token_audit.py`; see `docs/reference/REF-token-cost-map.md`.

| Denials | Rule |
|---|---|
| 165 | raw grep/rg over files |
| 115 | range covering the whole file |
| 90 | range over 60 lines |
| 79 | `cat FILE` |
| 78 | ad-hoc inline JSON parsing |
| 29 | raw `git log` |
| 9 | Grep content mode across a directory |
| 9 | raw `git diff` |
| 8 + 8 | unbounded `Get-Content`, `Select-String` over files |

## Why

A deny is cheap to emit but expensive to recover from: the retry pays a
cache read of the entire context. That trade is right when the blocked dump
is large. It is wrong when the dump is small. The whole-file rule
(`_covers_whole_file`) only fires on ranges of 60 lines or fewer — longer ones
hit the 60-line rule first — so all 115 of those denials blocked at most ~60
lines (well under 1k tokens) at a cost of ~21k each. The same holds for
`cat` on a short file. The 2026-10-09 audit session hit one itself:
`sed -n '1,30p'` on a template shorter than 30 lines.

## Options (not decided)

- **Let short whole-file reads through.** Deny `cat`/whole-file ranges only
  when the file is over `MAX_RANGE_LINES`; the hook already counts lines.
  Removes most of the 115 and some of the 79.
- **Rewrite instead of deny where the mapping is exact.** PreToolUse can
  return `updatedInput` (check the current hook docs before building):
  `grep -rn PAT PATH` → `sgrep PAT PATH`, `git log` → `gitbrief log`,
  `git diff` → `gitbrief hunks` — about 200 of the 612. Prefix the output
  with a note so the agent knows what actually ran.
- Keep denying where no exact mapping exists (inline JSON parsing, >60-line
  ranges).

Any change needs cases in `scripts/test-guard-hook.py`.
