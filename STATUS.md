# STATUS — LLM-tools

Last updated: 2026-12-31

Written to be read by an agent starting cold. Keep it under a screen. Each
tool's own `tools/<name>/STATUS.md` is the authority on that tool — this file is
the suite.

## Works

- **Nine tools are live:** `tokq`, `runlite`, `xread`, `sgrep`, `repomap`,
  `gitbrief`, `structo`, `repoindex`, `codediff`. `repoindex` is live both as the
  library behind `codediff` and as a CLI.
- All are stdlib-only Python, single-file except `repoindex`. Offline and
  deterministic; stdout and stderr pinned to UTF-8 at entry.
- Token budgets are on by default with `--max-tokens 0` as the escape hatch
  (`docs/decisions/0005`). Every tool that can grow degrades by summarising
  harder, never by truncating mid-thought.
- Shims in `bin/` put every tool on PATH for cmd/PowerShell and Git Bash/WSL.
- **The build list is closed** (`docs/decisions/0003`). `rq` and `testmap` were
  built, measured as never reached for, and archived (`0009`).
- As of this adoption the repo carries the CFS contract: `AGENTS.md` is the
  contract at 80 lines, `CLAUDE.md` is one line, all six doc kinds exist, and
  both gates run.
- **The MCP adapter shipped** (`docs/decisions/0004`, 2026-10-29):
  `mcp/server.py` (v0.1.3) serves the core four as thin passthroughs, with
  schemas measured at 674 tokens and a 60s per-call timeout. It is not
  registered anywhere yet, and whether it changes adoption is unmeasured
  (`mcp/STATUS.md`).
- `python scripts/test_all.py` runs every suite in parallel and states the
  result in one screen: nine tools, `mcp/`, `conformance/` and the guard hook
  (12 suites; counts live in each `STATUS.md`). Run 2026-12-22: all pass, 41s
  (structo's two memory tests are most of it).
- **2026-12-31 experiment:** `experiments/tokq-blood/` is tokq ported to the Blood
  language, same output. It is much faster on Linux, slower on Windows through
  `wsl.exe`; its `RESULTS.md` recommends not porting. Not a suite tool, not on
  PATH, not in `test_all.py`. It led to tokq v0.2.2, whose binary check is
  faster (`dir .` here: 254 to 189 ms on Windows).
- **2026-12-22 review:** `hooks/llm-tools-guard.py` had missed the 2026-10-28
  grep `-c`/`-l`/`-L`/`-q` allowance, which went only to the installed copy;
  it is back, and the hook's cases now run in `test_all.py`. structo reads
  large JSON ~3× faster; xread, structo and gitbrief write `\n` on Windows;
  `sgrep -c` works; gitbrief keeps C-quoted names intact. Removed as stale or
  redundant: `doc/`, `tools/tool_docs.md`, each tool's `CONTRIBUTING.md` and
  `CONVENTIONS.md`, the empty root `CHANGELOG.md`,
  `archive/possible-new-additions.md`.
- 2026-10-30: the four JS/TS scanner copies were reconciled (regex-literal
  handling) and `conformance/` now holds them together (ADR 0012, 25 passed
  plus 1 expected xfail): xread v0.8.2, repomap v0.6.5, repoindex v0.1.15,
  codediff v0.7.1. Since then only the CFS gate scripts changed (CFS-SPEC
  updates, DEC-0015/0016); no tool code.
- 2026-10-29 audit: five sessions filed 76 known issues and three fix waves
  (crashes/hangs/caps, wrong output, papercuts) resolved 75, archived under
  `docs/known-issues/archive/`. Each tool's CHANGELOG has its entries.
- The 2026-10-08 review's 24 known issues and 9 older ones are fixed and
  archived (2026-10-09), each pinned by a test that fails on the previous
  version. Among them: codediff filed a URL swap as a comment-only edit;
  runlite and tokq now budget by default (`docs/decisions/0011`);
  `gitbrief show COMMIT`, `structo -` (stdin) and `sgrep --plain` are new;
  `str.splitlines()` line drift is gone from five tools. Each tool's
  CHANGELOG has the details. One issue stayed open on purpose:
  `bounded-builtin-calls-treated-as-equivalent-to-sgrep` waited on usage
  data. On 2026-10-28 it was closed: 8 of 12 nudged sessions went on to
  use sgrep, so the Grep nudge stays and no line-count deny was added.
- 2026-10-21: the three issues filed 2026-10-10..12 are fixed and archived:
  runlite runs `.sh` scripts through Git Bash (v0.7.1); xread, repoindex and
  codediff read Rust symbols (xread v0.7.0, repoindex v0.1.8, codediff v0.6.2;
  symbols only, no Rust call graph, and `repoindex build` still skips `.rs`);
  codediff pairs markdown sections by heading path (v0.6.3).
- A review on 2026-09-24 fixed bugs in all nine tools — among them
  an sgrep budget loop quadratic in matching files (8 minutes at 20,000),
  an sgrep stderr deadlock, structo and xread misreading UTF-8 BOM files,
  gitbrief's `+0 -0` counts from a subdirectory, runlite `trace` inventing
  exception chains, and budget floors in five tools that were still
  O(input); each tool's CHANGELOG has its entry.
- `scripts/token_audit.py` ranks where session tokens go, from Claude Code
  transcripts. The 2026-10-09 run is in `docs/reference/REF-token-cost-map.md`:
  the suite's own output is under 2% of cost; context re-reads (71%) and
  the fixed prompt prefix (25%) are where the tokens go now.
  `scripts/prefix_breakdown.py` splits one session's prefix by part; with it,
  settings switches on 2026-10-09 cut a fresh CLI session's first call from
  52.9k to 21.7k tokens (the cost map's "Fixed prefix" section).

## Broken / stale

- **`CLAUDE.md` had been duplicating `AGENTS.md` and `INVARIANTS.md` for
  weeks.** Its "Suite-wide conventions" section restated rules that
  `INVARIANTS.md` already held as the authority — two copies of a rule, one of
  them loaded every turn. Removed rather than merged. ISS-0001.
- **`--sweep` in CFS-SPEC reported this repo as already migrated** because
  `AGENTS.md` had a routing table. It did not have the gates, and the 98-line
  `CLAUDE.md` was still being loaded. Fixed upstream in CFS-SPEC DEC-0011; the
  half-adoption is what this commit closes. ISS-0002.

## Next

- `START.md` is historical. It describes what each tool was originally for, not
  what it does now, and carries its own banner saying so. Nobody has decided
  whether it should be archived.
- Undecided after the 2026-12-22 review: delete `archive/rq` and
  `archive/testmap` (needs a record superseding 0009), whether the
  `repoindex` CLI earns its keep, and refreshing `docs/one-pager.md`.
- `docs/known-issues/guard-denials-cost-a-round-trip.md` was re-measured
  2026-10-28 (`scripts/token_audit.py --since 2026-10-10`): re-issues per
  API call did not drop (38.6 → 42.5 per 1k; 2.5% → 2.6% of cost), because
  100 of 101 grep denials are chained calls the rewrite cannot touch.
  Non-recursive grep `-c`/`-l`/`-L` and `-q` are now allowed (18 of the 101).
  Next candidate: chained `grep -n` on short named files, undecided.
- Open known issues: `guard-denials-cost-a-round-trip` (above),
  `sgrep-reads-piped-stdin-instead-of-the-folder`,
  `sgrep-silent-when-every-file-is-gitignored` and
  `sgrep-cmd-shim-splits-pattern-on-pipe`.
- Register the MCP adapter in an agent (Codex first, since it has no hooks)
  and record whether the core four get reached for more often.
- Review follow-ups (suggestions, not decided):
  - Duplicated code: the JS/TS scanner copies were reconciled on 2026-10-30
    and are now held together by `conformance/` (ADR 0012). Still without a
    check: `_git`/`fit`, and the Rust scanner (`xread.parse_rust`,
    `repoindex.extract._extract_rust`). Either can get a suite in
    `conformance/` in the same way.
  - A shared odd-input fixture set (BOM, CRLF, `\f`, spaces/quotes in
    paths, binary, empty) run against every tool.
  - One suite rule: exit 0 = found, 1 = none, 2 = error, never a traceback.
    Each `main` catches everything.
  - NUL-separated git output (`-z`) in gitbrief's status/numstat parses
    (codediff's are done).
