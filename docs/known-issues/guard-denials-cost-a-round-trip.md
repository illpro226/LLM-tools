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
**NARROWED 2026-10-28, still open.** The re-measure (below) found the
re-issue *rate* unchanged: the short-file allowance worked, the rewrite
almost never fires. A third allowance shipped the same day — grep `-c`,
`-l`, `-L` without recursion, and `-q`, are allowed even chained. Stays open
for the categories listed under "Re-measured".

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

## Re-measured 2026-10-28

`python scripts/token_audit.py --since 2026-10-10` (126 sessions,
2026-10-10..28) against the sessions before it still on disk (122 sessions;
the full-history run minus the post run):

| | before 10-10 | 10-10..28 |
|---|---|---|
| API calls | 15,151 | 7,218 |
| guard denials | 594 | 314 |
| extra round trips (re-issues) | 585 | 307 |
| re-issues per 1k API calls | 38.6 | 42.5 |
| re-issue share of session cost | 2.5% | 2.6% |

Sessions got shorter (57 calls vs 124), so denials per *session* halved, but
per API call nothing went away. By rule, per 1k API calls:

| Rule | before | after | post count |
|---|---|---|---|
| raw grep/rg over files | 10.5 | 14.0 | 101 |
| range over 60 lines | 5.9 | 13.9 | 100 |
| `cat FILE` | 5.0 | 3.5 | 25 |
| inline JSON parsing | 4.5 | 2.2 | 16 |
| `sgrep --plain` read directly (rule new 10-09) | 0.1 | 2.1 | 15 |
| whole-file range, file over 60 lines | — | 1.7 | 12 |
| raw `git log` | 1.8 | 1.7 | 12 |
| raw `git diff` | 0.6 | 0.8 | 6 |
| whole-file range, short file | 7.6 | 0 | 0 |

- The short-file allowance did its job: the 115 short whole-file denials are
  gone and `cat` fell by a third.
- The rewrite barely fired: 6 `"rewritten": true` rows in
  `.savings/events.jsonl` (5 sgrep, 1 gitbrief), 3 of them the 2026-10-09
  live test. **100 of the 101 grep denials are compound calls** — the
  search is chained after `cd`-plus-something, `ls`, `sed -n`, a build —
  and a rewrite only runs on a lone command, by design (`allow` would skip
  the prompt for everything chained with it).
- Over-60-line ranges more than doubled per call. That deny is intended
  (it is the dump the hook exists for), but it is now the largest bucket
  alongside grep.

**Shipped 2026-10-28:** grep/egrep/fgrep with `-c`, `-l`, `-L` and no
recursion (`-r`, `-R`, `-d`, `-D`, `--*recursive*`), or with `-q`, is
allowed anywhere in a call: it prints at most one line per file it names.
rg keeps the deny (it recurses by default), as does any call with `$` or a
backtick. Replaying all 294 post-10-10 shell denials through the old and new
hook flips 18 of the 101 grep denials to allow and nothing else; 15 new cases in
`scripts/test-guard-hook.py` (171 total, 0 failures, differential clean
apart from the 6 intended flips).

**Repo copy caught up 2026-12-22.** The 2026-10-28 change was made only to the
installed hook; `hooks/llm-tools-guard.py` lacked it until it was rewritten
here from the test cases. It also keeps the deny when the grep is piped onward.
`test_all.py` now runs the hook's cases against the repo copy.

Still open, by size:

- **grep printing matching lines, chained** (~83): mostly `grep -n PAT FILE`
  on one named source file next to `sed -n` reads. No exact rewrite exists
  for a chained call; candidates are allowing it when every named file is
  short (as `cat` is), or splitting the chain — neither decided.
- **ranges over 60 lines** (100): intended. If it keeps growing, the deny
  message, not the limit, is the thing to look at.
- **`cat`** (25), **inline JSON** (16), **`sgrep --plain`** (15),
  **`git log`/`git diff`** (18): small, each a deny that should stay.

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
