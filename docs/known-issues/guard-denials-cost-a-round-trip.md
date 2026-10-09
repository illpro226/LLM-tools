# guard-hook denials cost a full-context round trip each — 2.5% of all session cost

**MITIGATED 2026-10-09 (guard hook).** Both options below shipped. A
whole-file read of one file of <= 60 lines and <= 8 KB — `cat`,
PowerShell `Get-Content`, or a sed/head/tail/awk range covering it or
running to its end — is now allowed. A raw grep/rg, `git log` or
`git diff` whose every word maps exactly onto `sgrep`, `gitbrief log` or
`gitbrief hunks` now runs that instead (`updatedInput` + `allow`, verified
live on Claude Code 2.1.295), with a `[guard: ran `...` instead of ...]`
line echoed first. Anything without an exact mapping keeps its deny, and
so do inline JSON parsing and ranges over 60 lines, as recommended below.
Stays open until `scripts/token_audit.py`, re-run over sessions after
2026-10-09, shows how many of the 612 re-issues actually went away.

What the rewrite does not cover, by design:

- `gitbrief hunks` diffs HEAD, so a plain `git diff` is only rewritten
  when nothing is staged; refs, ranges, `--cached` and `--stat` keep the deny.
- grep patterns must mean the same to rg (no BRE `\ ( ) { } | + ?`); grep
  `-c`, `-A`/`-B`, `-v`, `-o`, rg `-r`/`--hidden` and repeated `-e` don't map.
- `allow` skips the permission prompt for the whole rewritten command, so
  only a lone command (optionally after `cd DIR &&`) with no `$(`/backticks
  is rewritten — a search chained after anything else is still denied.
  Bash only; PowerShell keeps the deny.
- Only on Claude Code >= 2.1.290 (`MIN_REWRITE_VERSION`, read from the
  session transcript): older builds skipped permission checks on rewritten
  input and are reported to ignore `updatedInput`, which with `allow` would
  run the raw dump unprompted. Older or unknown versions keep the deny.
  npmserv's last session ran 2.1.281, but the desktop app, which drives
  its sessions over SSH, has since staged 2.1.293 there, so rewrites start
  with its next desktop session. Its terminal `claude` (2.1.251 on
  2026-10-09) keeps the deny until it is updated.
- Savings rows for rewritten calls carry `"rewritten": true`: the suite tool
  ran, but the agent didn't choose it, so adoption counts should leave
  them out.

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

## Options (decided 2026-10-09: the first two built, the third kept)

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
