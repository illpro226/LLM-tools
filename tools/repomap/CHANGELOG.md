# repomap Changelog

- 2026-10-30: v0.6.5 — **a `/` after a string or regex literal is a
  division.** In `b: "8" / 2 }; const c = 1 / 3;` the `/` opened a regex
  that ate the `}`, the depth stayed at 1, and every later top-level
  symbol in the file was hidden. `instanceof` now permits a regex, and
  regex flags may contain `$`, as in the other copies. The four JS/TS scanner copies (xread, repomap, repoindex, codediff) are now checked against one corpus by `conformance/` (ADR 0012).
  1 new test (46 total).

- 2026-10-29: v0.6.4 — **a negative `--max-tokens` meant unbounded**
  (`max(0, N)`), so a typo like `-1` lifted the cap with no note (~100k
  tokens on a 3,000-file tree). N < 0 is now refused with exit 2
  (`must be >= 0`), as in sgrep v0.8.1; only `0` means unbounded. 1 new
  test (45 total).
- 2026-10-29: v0.6.3 — **a `{` inside a JS/TS regex literal hid every
  later top-level symbol** (`const r = /[{]/;` left depth at 1). The JS/TS
  scanner now strips a regex literal like a string: a `/` opens one after
  an operator or `( , = : [ ! & | ? { ;`, after `return`/`typeof`/`case`
  and similar keywords, or at the start of a line, and only when a closing
  `/` (outside a `[...]` class, escapes honoured) is on the same line;
  otherwise it is division. `<` and `>` do not open one, so JSX `</div>`
  is untouched. The C/C++ scanner is unchanged. 2 new tests (44 total).
- 2026-10-29: v0.6.2 — **`--focus` with an absolute path, or in another
  case on Windows, matched nothing**: it passed the existence check, then
  every file, the focused one included, collapsed to a count, exit 0. The
  focus is now resolved against DIR — an absolute path made relative (one
  outside DIR exits 2), each segment matched to its on-disk case. 2 new
  tests (42 total).
- 2026-10-29: v0.6.1 — **`repomap sub` ignored the repo root's
  `.gitignore`**: only DIR/.gitignore was read, so a subtree call mapped
  build output the repo ignores. Every `.gitignore` from DIR up to the
  enclosing repo root now applies, each relative to its own directory;
  slash-anchored rules match whole path segments, and an ancestor rule that
  would ignore DIR itself is dropped (a home-directory repo denying `/*`
  must not blank the map). 2 new tests (40 total).
- 2026-10-29: v0.6.0 — **DIR was repeated on every outline line**, so an
  absolute DIR got far fewer outlines (`repomap <abs>/tools/repoindex`: 7
  of 26, no signatures; relative: 19 with signatures) and the tree-only
  floor grew with len(DIR) — the budget tests failed from a long worktree
  path. Paths are now relative to DIR, which the header names once
  (`…, paths relative to it`); the tree root is `./` (ADR-009). The token
  estimate rounds up, so a render 1–3 bytes over the cap no longer passes.
  Output for DIR `.` is unchanged. 2 new tests (38 total).
- 2026-10-29: v0.5.1 — **stdout wrote CRLF on Windows**, one byte per
  line the bytes/4 budget never counted (a 3000-token cap printed ~3094),
  and `$(repomap …)` kept a stray CR on every line. stdout is now pinned to
  `newline="\n"`, as sgrep's is. 1 new test (36 total).
- 2026-10-09: v0.5.0 — fixes for three known issues and one shared one,
  each pinned by a test that fails on v0.4.0.
  **Test fixtures outranked the package they test.** `repomap
  tools/repoindex --max-tokens 1200` showed only fixture outlines: a
  fixture family (mathutil.py/.js/.go, each with `add`) mentions itself
  far more than modules get mentioned. The order is now weighted by path
  class (src 1.0, tests 0.5, fixtures/testdata 0.25, as sgrep classes
  paths), non-src headers carry the class, and an over-budget tree folds
  fixture directories first and says so. The same call now shows six
  package outlines instead of three fixtures.
  **A non-UTF-8 `.gitignore` tracebacked, and a BOM'd one un-ignored its
  first rule**; it is read as `utf-8-sig` with replacement.
  **`--focus ./pkg` matched nothing**; the path is normalized.
  **A form feed shifted every later `path:line`** (`str.splitlines()`);
  lines split on newlines only. 6 new tests (35 total).
- 2026-09-24: v0.4.0 — fixes from a suite review, each pinned by a test
  that fails on v0.3.0 (the ranking test pins equality with the old
  scores instead).
  **The ladder did not terminate on a wide directory.** Tree-only
  collapsed depth, which never shrinks a directory's own listing: a root
  of 3,000 files printed ~12,800 tokens against the 3,000 default, under a
  note claiming the budget. ADR-008 adds a last rung that lists at most N
  entries per directory (the largest N that fits) and counts the rest.
  **Ranking was O(files²).** Each file's score walked every other file:
  3.3 s of a 12 s run over Python's 1,853-file stdlib. Scores now come
  from identifier document frequencies — identical numbers (pinned against
  the pairwise count on the fixture and the whole suite), linear time.
  **A BOM'd Python file outlined as empty**, and defs under module-level
  `if`/`try`/`with` (platform splits, ImportError fallbacks) were missing.
  Files are read as `utf-8-sig`; those blocks are walked.
  **JS/TS depth drifted after a multi-line template literal**: the line
  holding the closing backtick was skipped whole, so a `{` after it never
  opened and a nested declaration read as top-level.
  4 new tests (29 total).
- 2026-07-31: v0.3.0 — `--max-tokens` now defaults to 3000 instead of unbounded
  (ADR-007, docs/decisions/0005-budgets-on-by-default.md); `--max-tokens 0`
  restores the old behaviour. `repomap .` on this repo drops from ~15,000
  to ~2,900 tokens with no flag passed. 4 new tests (25 total).
  Also: stderr pinned to UTF-8 at entry alongside stdout — error messages
  carry the same non-ASCII punctuation as normal output, and on a cp1252
  console reached the caller as invalid UTF-8 bytes.
- 2026-07-27: v0.2.0 — `--focus PATH` now narrows instead of merely
  ranking: unfocused files collapse to `path [refs N] (K symbols)` with a
  note. Runs of 3+ `test_*` functions collapse to one counted line, so a
  well-tested file no longer costs more to map. stdout pinned to UTF-8 so
  non-ASCII file content survives a cp1252 console. 21 tests.
  Closes docs/known-issues/repomap-focus-does-not-narrow-output.md and
  the repomap half of non-ascii-output-mangled-on-windows.md.
- 2026-07-07: v0.1.0 — initial implementation. Single-file stdlib CLI:
  pruned tree (+ root `.gitignore` subset), top-level symbol outlines for
  Python/JS/TS/Go/Rust/C-C++ plus a generic fallback, identifier-occurrence
  ranking, `--focus`, `--max-tokens` staged degradation (collapse tree →
  drop outlines → drop signatures → tree-only). 18 fixture tests.
  ADR-004 (stdlib parsers, no tree-sitter), ADR-005 (index ranking deferred).
- 2026-07-06: Added initial documentation scaffold.
