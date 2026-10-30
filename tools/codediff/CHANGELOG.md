# codediff Changelog

- 2026-10-30: v0.7.1 - **span widening reads JS/TS regex literals.**
  `_brace_end`, which widens a one-line span to its closing `}`, skipped
  strings and comments but not regexes, so `const re = /\}/g;` closed a
  function body on its second line and later body edits read as
  module-level. It now tracks the previous token and skips a regex as
  `_code_skeleton` does. Shared with the other JS/TS scanners: `<` and `>`
  no longer permit a regex (JSX `</p>`), `instanceof` does, a regex with
  no closing `/` on its line is a division, and flags belong to the
  literal. `_code_skeleton(..., literals=False)` gives the view
  `conformance/` compares (ADR 0012). 6 new tests (112 total).

- 2026-10-29: v0.7.0 - **Wave-3 papercuts.** (1) The budget ladder gains a
  rung before counts-only that keeps the largest per-section head that fits,
  with a `(… N more)` tail: a 1500-file range at the default budget printed
  429 bytes of bare counts and now prints ~12 KB with the first 378 API
  entries and their `path:line` (known-issue
  codediff-budget-ladder-jumps-to-counts-only). (2) A Python docstring-only
  edit reports as Mechanical `~ alpha()  docstring changed`, not Behavior
  (codediff-docstring-change-classified-as-behavior). (3) In a repo with no
  commits, the default and `--staged` targets diff against the empty tree
  instead of failing with git's `ambiguous argument 'HEAD'`, and `codediff
  HEAD` says `no commits yet` (codediff-unborn-repo-raw-git-error). (4)
  `CODEDIFF_NO_CEILING=0` (or `false`/`no`/`off`) no longer lifts the
  ceiling, and a discovery failure caused by the `$HOME` ceiling names
  `CODEDIFF_NO_CEILING=1` (gitbrief-codediff-ceiling-refusal-reads-as-not-a-repo).
  10 new tests (106 total). Tests run codediff in-process (`run_cli`
  keeps two on the real entry point) and copy session-built fixture repos:
  suite 91.9 s → 69.1 s on the same 106 tests
  (gitbrief-codediff-test-suites-take-100s).
- 2026-10-29: v0.6.9 - **Blob reads are batched.** Contents were read with one
  `git show` per file side: 3000 process spawns on a 1500-file range, ~232 s
  on Windows with nothing printed, and a budget did not help. All blobs now
  come from one `git cat-file --batch`; the same range takes ~10.4 s
  (`gitbrief pr`: ~6.1 s) with byte-identical output. 2 new tests (96 total)
  (known-issue codediff-one-git-show-per-file-side-is-slow).
- 2026-10-29: v0.6.8 - **Decorators and nested-class methods are attributed.**
  repoindex starts a span at the `def`, so an added `@functools.lru_cache`
  sat outside every symbol and read as `module-level code changed`; it now
  reports as `~ beta()  decorator added: @functools.lru_cache` (API changes
  for a public symbol, Behavior otherwise). repoindex extracts one level of
  methods, so a signature change to `Outer.Inner.m` read as `~ Outer  body
  changed`, identical to a body edit. Defs nested deeper are now read from
  indentation inside the changed class (a heuristic over the source, like
  header text — not a second parser, ADR-001): their signature changes,
  additions and removals are reported by qualified name, and a body edit
  wholly inside one names it (`~ Outer.Inner.m()  body changed`). 4 new
  tests (94 total) (known-issue
  codediff-python-decorator-and-nested-class-misattributed).
- 2026-10-29: v0.6.7 - **A move is reported, and a changed file never
  summarizes as nothing.** Swapping two unchanged functions, or two unchanged
  markdown sections, printed no section at all: pairing by name found
  identical bodies on both sides. Symbols and sections whose order changed
  relative to the rest (outside the longest in-order run) now report as
  `beta() moved (no content change)` under Mechanical and `~ Usage (section
  moved)` under Doc changes; a moved class is one line, not one per method.
  Any changed file that still produces no entry gets one: `~ changed outside
  every analyzed symbol (imports, comments or blank lines)` under Behavior
  for code (an added import can change what runs), `whitespace-only` under
  Mechanical for markdown. 4 new tests (90 total) (known-issue
  codediff-moves-report-nothing).
- 2026-10-29: v0.6.6 - **JS/TS/Go body edits name their symbol.** repoindex
  reports `line_end == line_start` for these languages, so a body line sat
  inside no symbol span and every function-body edit read as `module-level
  code changed`. A one-line span is now widened to the declaration's closing
  brace (a scanner that skips strings, comments and braces inside parameter
  types); a span repoindex already widened is left alone. 4 new tests (86
  total) (known-issue codediff-js-ts-go-body-changes-read-as-module-level).
- 2026-10-29: v0.6.5 - **A multi-revision spec is rejected.** `HEAD^@` and
  `HEAD^!` made `rev-parse --verify` exit 1 while still printing every
  revision they expand to; only stdout was checked, so the run was labelled
  "working tree vs HEAD^@" while showing `git diff <p1> <p2>`, and exited 0.
  Each side of a target must now name exactly one revision, else exit 2 with
  `unknown revision: … (expected one revision or A..B)`. 3 new tests (82
  total) (known-issue codediff-multi-rev-spec-accepted-as-revision).
- 2026-10-29: v0.6.4 - **A type-width change is a signature change.** The
  literal mask matched digits inside identifiers, so `u32` → `u64`, `int32` →
  `int64` or `Vec2` → `Vec3` compared equal and a changed `pub fn` signature
  read as `body changed`, with no API entry and no public-API flag. Numbers
  are now masked only as whole tokens. 5 new tests (79 total) (known-issue
  codediff-type-width-signature-change-hidden-as-body).
- 2026-10-21: v0.6.3 - **A repeated markdown heading no longer shifts every
  pairing.** Sections were keyed by level, title and occurrence number, so a
  new `## [1.3.0]` entry made each later `### Added` pair with the previous
  version's, and a changelog insertion read as ~40 rewritten sections. Keys now
  carry the heading path (`## [1.2.2] > ### Fixed`), and a title repeated under
  one parent pairs identical sections first, then the most similar, then in
  order. An insert-only changelog edit reports only the new sections. 3 new
  tests (74 total) (known-issue codediff-repeated-markdown-headings-misreported).
- 2026-10-21: v0.6.2 - **Rust changes are analyzed.** A change to `.rs` files
  was listed under `not analyzed` because repoindex had no Rust extractor.
  repoindex v0.1.8 now supplies symbols, so API, removed and behavior sections
  cover Rust. 1 new test (71 total) (known-issue
  xread-symbol-and-codediff-skip-rust).
- 2026-10-09: v0.6.1 — **a form feed misplaced changes.** Sources were
  split with `str.splitlines()`, which also breaks on `\f` and U+2028,
  while ast numbers lines by newlines only; an edit inside `f()` below a
  form-feed page break read as `module-level code changed` two lines
  down. Lines now split on newlines only. 1 new test (70 total).
- 2026-10-09: v0.6.0 — fixes for four known issues from the 2026-10-08
  review, each pinned by a test that fails on v0.5.0.
  **An endpoint swap read as a comment edit.** The JS/TS/Go "comment-only"
  check stripped `//` to end of line with a regex that knew nothing about
  strings, so `"https://api.prod…"` → `"https://evil…"` compared equal and
  was filed under Mechanical with no flag. Comments are now stripped by a
  scanner that keeps string, template and regex literals verbatim.
  **A change outside every symbol produced no entry.** repoindex does not
  extract a plain `export const URL = "…"` or a top-level statement, so the
  header counted the file and no section named it. Such a change now
  reports `~ module-level code changed` at its first line (blank, comment
  and import lines aside).
  **Untracked paths with spaces went unanalyzed**, read as `"my file.py"`
  with the quotes; `git diff --name-status` and `git status` now run with
  `-z`. **A rename made the unanalyzed share ~50× too small**: numstat rows
  were keyed `old => new`, matched nothing, and the whole renamed file was
  counted as changed. numstat runs with `-z` too, and whole-file sizes
  stand in for untracked files only.
  **`risk = 5` in `.codediff.toml` and a damaged index raised
  tracebacks**; they are now an exit-2 error and a note respectively.
  14 new tests (69 total).
- 2026-09-24: v0.5.0 — fixes from a suite review, each pinned by a test
  that fails on v0.4.0.
  **A body edit was reported as a changed default.** Python signatures were
  cut at the first `#`, string or not, so `def paint(color="#fff"):` lost
  its closing paren, the "signature" ran on into the body, and changing
  `x = 1` to `x = 2` printed `~ paint()  default 1 → 2` — a false API
  claim. Comments are now stripped outside string literals only, and paren
  depth and the closing colon are read from a string-blanked skeleton.
  **A UTF-8 BOM hid every change in a file.** `ast.parse` rejects U+FEFF,
  so both sides parsed to no symbols and a real edit summarized as
  nothing. Worktree reads use `utf-8-sig` and blob reads drop the mark.
  **The floor was O(files).** Every unanalyzed file was named at every
  rung, so 300 changed assets kept the output over any budget; reduced
  rungs now name 5 and count the rest.
  **`test/` and `__tests__/` were source.** Only `tests/` marked a test
  directory, so jest (`__tests__`) and mocha/Maven (`test/`) suites were
  analyzed as behaviour changes and raised coverage flags against
  themselves.
  Also: the implicit `repoindex update` capture pins utf-8 (INVARIANTS: a
  non-ASCII path in its output could raise `UnicodeDecodeError` there);
  `diff.relative` is pinned off like gitbrief; a modified file is extracted
  once instead of twice. **Risk flags crashed under a `#` in the repo
  path**: the index was opened through an unquoted sqlite URI, so a `C#`
  project folder lost `?mode=ro`, an empty db was created beside the repo,
  and "no such table: tests" escaped as a traceback; the URI is now
  percent-quoted. 6 new tests (55 total).
- 2026-09-11: v0.4.0 — new `Doc changes` section: markdown files get a
  structural pass (headings added/removed, bodies moved, fenced code
  changed) instead of falling out as "not analyzed" (ADR-009). Whatever
  remains unanalyzed is now stated as a share of the whole change —
  `4 of 6 files, 61% of changed lines not analyzed` — rather than as a
  trailing parenthetical, so the summary declares its own incompleteness.
  `--json` gains `unanalyzed_share`. Closes
  docs/known-issues/codediff-skips-markdown-so-doc-heavy-diffs-read-as-trivial.md.
  11 new tests (49 total).

- 2026-07-31: v0.3.1 — git repository discovery is bounded by
  `GIT_CEILING_DIRECTORIES`, defaulted to `$HOME` (ADR-008). Without it, a
  run outside any project walked up to a home directory that is itself a
  repo and scanned the whole tree — a multi-minute hang, not an error.
  Repos below `$HOME` are unaffected; `CODEDIFF_NO_CEILING=1` or your own
  `GIT_CEILING_DIRECTORIES` overrides. 4 new tests (38 total).
- 2026-07-31: v0.3.0 — `--max-tokens` now defaults to 3000 instead of unbounded
  (ADR-007, docs/decisions/0005-budgets-on-by-default.md); `--json` stays
  full because a truncated payload is not parseable, and `--max-tokens 0`
  restores the old behaviour for text. 2 new tests (34 total).
  Also: stderr pinned to UTF-8 at entry alongside stdout — error messages
  carry the same non-ASCII punctuation as normal output, and on a cp1252
  console reached the caller as invalid UTF-8 bytes.
- 2026-07-27: v0.2.0 — new `Tests` section: changed test files report one
  counted line (`+29 tests, +1 helper`) instead of enumerating every test
  function under API/Behavior. Test symbols therefore no longer inflate the
  behavior-delta or public-API risk flags — a better-tested change no longer
  reads as a riskier one. stdout pinned to UTF-8. 32 tests.
  Closes docs/known-issues/codediff-enumerates-every-new-test.md.
- 2026-07-11: v0.1.1 — the implicit `repoindex update` passes the
  `shutil.which()`-resolved path to `subprocess` instead of the bare
  command name (Windows `.cmd` PATH shims raise `FileNotFoundError` from
  a bare name; same fix as rq v0.1.2 and testmap v0.1.1). 28 tests.
- 2026-07-10: v0.1.0 — initial implementation. Symbol-level diff on
  `repoindex.extract` (both sides), sections API/Behavior/Removed/
  Mechanical, rename detection, flat explainable risk flags with
  `.codediff.toml` config and `tests`-table coverage joins, `--json`,
  `--max-tokens` level-wise degradation, 28 tests. Fixed worktree reads
  to resolve against the repo root so subdirectory invocation works.
- 2026-07-06: Added initial documentation scaffold.
