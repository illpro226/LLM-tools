# Per-tool gotchas and test quirks

Moved out of `CLAUDE.md` when the suite adopted the CFS structure, unchanged.
These were being loaded on every turn of every session, including the many that
touched one tool or none.

Per-tool design rationale lives in each `tools/<name>/DECISIONS.md` and current
state in its `STATUS.md`. This file holds only what bites you if you do not know
it in advance.

## What bites you

| tool | gotcha |
|---|---|
| `tokq` | Uses `tiktoken` (o200k_base) if installed, else a bytes/3.7 heuristic; always states which. |
| `runlite` | Passes the wrapped command's exit code through; 125/127 are reserved for its own failures. `trace` wraps nothing, so it uses its own: 0 distilled, 1 no recognizable trace, 125 internal. |
| `xread` | Python via `ast`; JS/TS, Rust, markdown and Prisma via heuristic scanners, so spans can be approximate. A `--query` miss prints `no blocks match …` and exits 1, like sgrep. A file that does not parse or a `--symbol` that is not found exits 2, but what did resolve still prints (failures on stderr, inline for `--headings`). |
| `sgrep` | Needs the `rg` binary at runtime (PATH, `--rg`, or `SGREP_RG`). Exits 1 on no matches, 2 on error — **including when some paths failed but others matched**: the matches still print, and the error is on stderr. As a pipe stage (`| sort | uniq -c`) use `--plain`: grep-style rows, no headers or fold markers, refused rather than truncated over budget. |
| `repomap` | `--focus PATH` **narrows, it does not merely rank**: everything outside the focus collapses to one line. |
| `gitbrief` | Read-only git plumbing; renames off, `--no-optional-locks`. `show` takes a FILE or a COMMIT (any branch); a name that is neither exits 2. Git discovery stops at `$HOME`, so a run outside a project cannot adopt a dotfiles repo and scan your home tree (`GITBRIEF_NO_CEILING=1` overrides). |
| `structo` | Streams everything (memory O(schema+samples)). `-` (or piped input with no FILE) reads stdin; `--format` skips detection. `--select`/`--raw` **refuse rather than truncate** when over an explicit budget — they feed `awk`/`sort`, not context. A leading `[N]` in `--path` picks JSONL record N. |
| `repoindex` | `extract()` is pure and filesystem-free (`codediff` reuses it on git blobs). Every ref is tagged `resolved` or `heuristic`, never dropped. `update` is incremental. |
| `codediff` | There is no `--llm` flag — `--json` **is** the narrator payload. Risk is a flat list of explainable flags, never a grade (decision 0002). Markdown gets a structural pass (headings/fenced code, paired by heading path), not a symbol one (ADR-009); Rust is symbols only (no refs/imports); what is still unanalyzed is reported as a share of the change, so read that line before trusting the summary as complete. Same `$HOME` git ceiling as `gitbrief` (`CODEDIFF_NO_CEILING=1`). Exit 0 ok, 2 usage/git error. |
| `mcp` | Tools run in the **server's** working directory (whichever directory the client launched it from) unless a call passes `cwd`. Text is the CLI's output, verbatim. Child stdin is closed, so `structo` needs a `file` (there is no stdin mode). A CLI's nonzero exit is a result with `isError: true` (its stdout then stderr); only a malformed call (unknown tool or argument, missing required) is a JSON-RPC -32602. |

## Test-suite quirks

Each tool is self-contained: `cd tools/<name>` then `python -m pytest`. Archived
tools test the same way from `archive/rq/` and `archive/testmap/`.

| tool | note |
|---|---|
| `runlite` | Canned-log and canned-trace fixtures; no real toolchains needed. |
| `sgrep` | Real-`rg` tests skip when `rg` is absent. |
| `gitbrief`, `codediff` | Build temp repos; need `git` on PATH (`codediff` also needs the sibling `repoindex` importable). |
| `structo` | `-m "not slow"` skips the memory test. |
| `mcp` | Tests from `mcp/`, not `tools/`. Parity tests run the real CLIs and the server against this repo's own files and git history. |
| `repomap` | Paths in the map are relative to DIR, which the header names once (`…, paths relative to it`): join them to DIR before `xread` when DIR is not `.`. |

## Default token budgets

Budgets are on by default (`docs/decisions/0005`, `0011`); `--max-tokens 0` is the escape
hatch.

| tool | default `--max-tokens` |
|---|---|
| `sgrep` | 1500 |
| `xread`, `structo`, `gitbrief`, `runlite`, `tokq` | 2000 |
| `repomap`, `codediff` | 3000 |

All tools are stdlib-only Python, single-file except `repoindex` (a package).
Stdout **and** stderr are pinned to UTF-8 at entry; every tool is offline and
deterministic.

## Environment variables

There is no `.env` file and nothing loads one. These are read directly from the
process environment, and none is a secret.

| variable | tool | effect |
|---|---|---|
| `SGREP_RG` | `sgrep` | Path to the `rg` binary, when it is not on PATH. Also settable with `--rg`. |
| `GITBRIEF_NO_CEILING` | `gitbrief` | Lifts the `$HOME` git-discovery ceiling. |
| `CODEDIFF_NO_CEILING` | `codediff` | The same, for `codediff`. |
| `CODEDIFF_REPOINDEX` | `codediff` | Directory containing the `repoindex` package, when it is not installed and not the sibling checkout. Also settable with `--repoindex-lib`. |
| `TOKQ_TOKENIZER` | `tokq` | `auto`, `tiktoken` or `heuristic`. Also settable with `--tokenizer`. |
| `LLM_TOOLS_SAVINGS_ROOT` | guard hook | Checkout that receives the savings log (`.savings/`, `savings_record.md`). |
| `CODEDIFF_REPOINDEX_BIN` | `codediff` | `repoindex` command for the implicit `update` before the test-coverage flags. Also settable with `--repoindex`. |

See `docs/decisions/0010-no-env-example.md` for why there is no
`.env.example` despite the audit asking for one.
