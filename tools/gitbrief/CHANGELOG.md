# gitbrief Changelog

- 2026-12-22: v0.5.1 — **`hunks` garbled a file name git C-quotes**: `q"x.py`
  printed as `/q\"x.py"`, and an empty or binary file with such a name was
  dropped. It now keeps its quotes, as in the status table. **Output lines end in `\n` on Windows too**; each
  used to end in `\r\n`, one wasted token a line
  (known-issue mcp-text-content-carries-crlf-on-windows).
  3 new tests (70 total).

- 2026-10-29: v0.5.0 — **Wave-3 papercuts.** (1) Diffs are read without
  universal-newline translation, so LF → CRLF no longer shows as identical
  `-`/`+` lines: the file row says `line endings only: LF → CRLF` and the
  changed lines end in `␍` when a file's endings disagree (both sides CRLF
  carry no marks) (known-issue gitbrief-hunks-line-ending-change-invisible).
  (2) `hunks PATH` for a path neither on disk nor tracked exits 2 with `no
  such file in the repo or working tree`, and an untracked one says so,
  instead of `no changes in` (gitbrief-hunks-nonexistent-path-says-no-changes).
  (3) `log` and `pr` keep the largest commit prefix that fits: a 302-commit
  log at the default budget printed 1 commit (126 bytes) and now prints 88
  (~8 KB); `pr`'s fixed 3-commit rung is gone
  (gitbrief-log-and-pr-ladders-overshoot-downward). (4)
  `GITBRIEF_NO_CEILING=0` (or `false`/`no`/`off`) no longer lifts the
  ceiling, and a discovery failure caused by the `$HOME` ceiling names
  `GITBRIEF_NO_CEILING=1` (gitbrief-codediff-ceiling-refusal-reads-as-not-a-repo).
  Test repos are built once per session and copied per test: suite 135.6 s
  → 55.9 s (gitbrief-codediff-test-suites-take-100s). 11 new tests (67 total).
- 2026-10-29: v0.4.4 — **`show A..B` failed with a cut-off git error.**
  `rev-parse --verify` exits 1 on a range but still prints both ends, and
  only stdout was checked, so the two-line string reached `git log` as one
  revision. `show` and `pr` now say `X is a range; show takes one commit,
  not a range` (exit 2) for `A..B`, `A...B`, `X^@`, `X^!`, `X^-`.
  5 new tests (56 total).
- 2026-10-29: v0.4.3 — **`pr` dropped its symbol list and file list
  without a word** under the budget, so a missing "changed symbols"
  section read as "none found". Each cut now adds one line, e.g.
  `(2 commit lines, per-file list (6 files), changed symbols (1 file)
  dropped for --max-tokens 50)`. `log`'s elision note now names the cap
  value too. The `pr` floor is ~50 tokens with the note. 2 new tests
  (51 total).
- 2026-10-29: v0.4.2 — **`--max-tokens` before a subcommand was ignored.**
  `gitbrief --max-tokens 20 log -n 30` printed the whole log: each
  subparser's own default (2000) overwrote the top-level value. The
  subcommands' copy of the flag now has no default, so either position
  applies; after the subcommand wins if both are given. 1 new test
  (49 total).
- 2026-10-09: v0.4.1 — **a form feed split a diff line in two.** Diff
  output and `pr`'s JS/TS sources were split with `str.splitlines()`,
  which also breaks on `\f` and U+2028: `-a<FF>b` printed as `-a` and
  the rest was dropped, and symbol line numbers after one shifted.
  Lines now split on newlines only. 1 new test (48 total).
- 2026-10-09: v0.4.0 — fixes for six known issues, each pinned by a test
  that fails on v0.3.0.
  **`show` said "no changes" for anything that was not a changed file.**
  A commit SHA (on this branch or another) and a mistyped path both read
  as a definite "no changes in X". `show COMMIT` now prints that commit's
  hunks against its first parent, through the `hunks` ladder. A name that
  is neither a file nor a commit exits 2. A file wins when a name is both.
  **`hunks` said "no changes" for binary, mode-only and empty files.**
  Those diffs have no `---`/`+++` lines, which were the only source of the
  path. The path now comes from the `diff --git` header (spaces included),
  and such files list as `path (new file, binary)`,
  `path (mode 100644 → 100755)`, `path (new file, empty)`. Also, a removed
  line starting `-- ` (an SQL comment) no longer reads as a file header.
  **`log` turned git errors into "no matching commits"**: exit 128 was
  accepted for every call, not only on an unborn branch.
  **`pr` printed at most 1000 as the commit count**: the count now comes
  from `rev-list --count`, and the listing cap is announced.
  **The default view dropped its file lists without a word** under a
  budget; it now says `(file lists dropped for --max-tokens N)`.
  11 new tests (47 total).
- 2026-09-24: v0.3.0 — fixes from a suite review, each pinned by a test
  that fails on v0.2.1.
  **Every count read `+0 -0` from a subdirectory.** Porcelain v2 status
  honours `status.relativePaths` and printed cwd-relative paths, while
  `diff --numstat` is always root-relative, so no stats lookup matched. The
  config is now pinned off: paths are root-relative everywhere (as `hunks`
  and `pr` already were) and the counts are right from any directory.
  Untracked line counts resolve against the toplevel, and `show` still
  recognises an untracked file named relative to the cwd.
  **User diff config reshaped parsed diffs.** With `diff.noprefix=true`,
  `hunks` stripped two characters off every path (`ols/tokq/README.md`);
  an external diff driver replaced the patch entirely. Parsed diffs now
  pin `--src-prefix=a/ --dst-prefix=b/ --no-ext-diff`, and
  `diff.relative` is pinned off.
  **The `hunks` floor was O(files).** One count line per file ignored the
  budget on a wide diff; the last rung now keeps the head of the list and
  totals the rest (`(… N more files, +P -M, for --max-tokens N)`).
  **`pr` was ~50 ms of process start per file side.** Blobs now come
  through one `git cat-file --batch` and ranges through `-U0` diffs 100
  paths at a time (anything the batch cannot key falls back to the
  per-file call): 6.7 s → 0.7 s on a 42-file branch, output byte-identical.
  Its Python scan also sees defs under module-level `if`/`try`/`with`, a
  BOM no longer turns a file's symbols into none, and the JS/TS scan
  counts code after a multi-line template's closing backtick.
  6 new tests (36 total).
- 2026-07-31: v0.2.1 — git repository discovery is bounded by
  `GIT_CEILING_DIRECTORIES`, defaulted to `$HOME` (ADR-007). Without it, a
  run outside any project walked up to a home directory that is itself a
  repo and scanned the whole tree — a multi-minute hang, not an error.
  Repos below `$HOME` are unaffected; `GITBRIEF_NO_CEILING=1` or your own
  `GIT_CEILING_DIRECTORIES` overrides. 4 new tests (30 total).
- 2026-07-31: v0.2.0 — `--max-tokens` now defaults to 2000 instead of unbounded
  (ADR-006, docs/decisions/0005-budgets-on-by-default.md); `--max-tokens 0`
  restores the old behaviour. `gitbrief hunks` on this repo's working diff
  drops from ~2,900 to ~310 tokens with no flag passed. 4 new tests
  (26 total).
  Also: stderr pinned to UTF-8 at entry alongside stdout — error messages
  carry the same non-ASCII punctuation as normal output, and on a cp1252
  console reached the caller as invalid UTF-8 bytes.
- 2026-07-27: v0.1.1 — stdout pinned to UTF-8 so echoed file content keeps
  its non-ASCII characters on Windows. Closes the gitbrief half of
  docs/known-issues/non-ascii-output-mangled-on-windows.md.
- 2026-07-08: v0.1.0 — initial implementation. Single-file stdlib CLI over
  git plumbing: default status+diffstat view with drift and last commits,
  `hunks` (U1), `show` (single-file full diff), `log` filters, `pr BASE`
  with stdlib changed-symbol lists (Python/JS-TS). `--max-tokens` staged
  degradation per mode; read-only enforced (`--no-optional-locks`,
  snapshot-tested). 20 temp-repo tests. ADR-005 (stdlib symbol extraction
  supersedes optional tree-sitter).
- 2026-07-06: Added initial documentation scaffold.
