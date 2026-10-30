# repoindex Changelog

- 2026-10-30: v0.1.15 - **JSX closing tags and division after a literal
  no longer open regexes.** `<` and `>` permitted a regex, so
  `<p>x</p>{b && <i/>}` read `/p>{b && <i/` as one: the `{` vanished and
  the depth skewed (xread and repomap already left `<`/`>` out). And a `/`
  after a string or regex literal (`"8" / 2 ... 1 / 3`) opened a regex
  that could eat a brace. The four JS/TS scanner copies (xread, repomap, repoindex, codediff) are now checked against one corpus by `conformance/` (ADR 0012).
  1 new test (94 total).

- 2026-10-29: v0.1.14 - **`sql` on a corrupt index says to rebuild.** It
  printed the bare sqlite error (`repoindex sql: file is not a database`),
  which reads like a bad query. When a query fails and the index does not
  open with its `files` table, the message names the index file as
  unreadable and says to run `repoindex build` (exit 2, as before). Query errors on a healthy index are unchanged.
  4 new tests (93 total).
- 2026-10-29: v0.1.13 - **`sql` output carries no padding waste.** Columns
  were padded to their widest whole value, so a multi-line cell
  (`select sql from sqlite_master`) padded every line out to its full length:
  ~65% of the output was spaces (6022 -> 2423 bytes on this repo's index).
  Cells are now split into lines and measured per line, the last column is
  never padded, and no line has trailing whitespace. 1 new test (89 total)
  (known-issue `repoindex-sql-output-padded-with-whitespace`).
- 2026-10-29: v0.1.12 - **JS/TS and Go symbols span their body.** Every
  JS/TS/Go symbol was stored with `line_end == line_start`, so codediff read
  a function-body edit as "module-level code changed". JS/TS symbols now end
  on the line where the brace depth returns to the declaration's depth
  after opening a body, or on the first `;` at that depth if no brace opens
  (`const f = x => x + 1;`); Go declarations end where the combined `{}`/`()`
  depth returns to 0. The JS/TS noise stripper now also removes regex
  literals (a `{` in `/\{/` raised the depth for good and lost every later
  declaration); a new Go stripper drops comments, strings, runes and
  multi-line raw strings, and a column-0 `func` inside a raw string is no
  longer a declaration. 4 new tests (88 total) (known-issue
  `repoindex-js-ts-go-symbol-spans-are-one-line`).
- 2026-10-29: v0.1.11 - **A file that fails to parse is recorded, not
  silently empty.** `ExtractedFile` has a new `parse_error` field (None when
  the parse succeeded). The extractor catches `SyntaxError`, plus the
  `RecursionError`, `MemoryError` and `ValueError` that deep nesting or NUL bytes raise,
  and a new `parse_errors(file, error)` table records each one. `build`,
  `update` and `status` print `N file(s) could not be parsed`.
  **Migration (ADR-001):** additive only. An older index gains the empty
  table on its next `update`, but unchanged files are not re-parsed then, so
  run `build` to backfill. Until then `status` says the index predates
  parse-error tracking. 4 new tests (84 total) (known-issue
  repoindex-unparsable-file-indexed-silently-empty).
- 2026-10-29: v0.1.10 - **The root is resolved, not assumed.** Without
  `--root`, repoindex uses the git toplevel (the search stops at `$HOME`, as in
  codediff and gitbrief; `GIT_CEILING_DIRECTORIES` wins if set), else the
  nearest ancestor with a `.repoindex/`, else refuses with
  `pass --root DIR` (exit 2). From a subdirectory it used to build a second,
  partial index and write a stray `.gitignore`. **`--root` must be an existing
  directory**: a missing one is no longer created, and a file is no longer a
  traceback; both are `repoindex: --root X: not a directory`, exit 2. 5 new
  tests (80 total) (known-issues repoindex-root-not-validated,
  repoindex-subdir-run-creates-nested-index).
- 2026-10-29: v0.1.9 - **`build` is atomic.** It writes a temp file in
  `.repoindex/` and `os.replace`s it over the old index (retrying briefly on
  Windows while a reader holds it), so readers never see an empty index and
  concurrent builds all succeed. **A corrupt, empty, truncated or directory
  `index.db` is a one-line error** (exit 2) naming the file and saying to run
  `repoindex build`; `update` rebuilds a corrupt index instead. 10 new tests
  (75 total) (known-issues repoindex-build-is-not-atomic,
  repoindex-corrupt-index-traceback).
- 2026-10-21: v0.1.8 - **`extract` reads Rust symbols.** `.rs` is detected and
  parsed into symbols with brace-counted spans (struct/enum/union as `class`,
  trait as `interface`, fn/macro as `func`, impl and trait fns as
  `Type.method`). Symbols only: no refs, imports or inherits, and `.rs` is not
  in the `walk` extension list, so `repoindex build` still skips Rust and the
  change reaches only codediff, which calls `extract` directly. 1 new test
  (65 total) (known-issue xread-symbol-and-codediff-skip-rust).
- 2026-10-09: v0.1.7 — fixes pinned by tests that fail on v0.1.6.
  **Every symbol after a multi-line template literal was lost.** A `{`
  inside the literal raised the brace depth for good, so nothing later
  was top level, in repoindex and in codediff, which parses through it.
  xread, repomap and gitbrief had the template-literal state already;
  this copy of the scanner never got it. **A BOM'd `.gitignore` dropped
  its first rule** (now `utf-8-sig`). **A form feed shifted every later
  JS/TS/Go line number** (`str.splitlines()`); lines split on newlines
  only. 3 new tests (64 total).
- 2026-09-24: v0.1.6 — fixes from a suite review, each pinned by a test
  that fails on v0.1.5. **The read-only `sql` could create a database.**
  Its URI was not quoted, so a `#` in the repo path (a `C#` project folder)
  began the URI fragment: the path was cut at it, `?mode=ro` went with it,
  sqlite created an empty db named after the truncated path beside the
  repo, and the query failed with "no such table". The URI is now
  percent-quoted (`ro_uri`). **`.gitignore` never pruned a directory.**
  Patterns were matched against files only, so `out/` or `generated/`
  excluded nothing beneath it and every source file there was indexed; the
  walk now prunes matching directories, as repomap's does. **A BOM'd
  Python file indexed with no symbols** (U+FEFF is a syntax error to
  `ast.parse`); sources are read as `utf-8-sig` — such files re-extract once
  on the next `update`, since their content hash changes. A non-utf-8
  `.gitignore` or `go.mod` no longer aborts the build. 3 new tests (61
  total).
- 2026-07-31: stderr pinned to UTF-8 at entry alongside stdout. Error messages
  carry the same non-ASCII punctuation as normal output (em dashes,
  ellipses, arrows); on a cp1252 console they reached the caller as
  invalid UTF-8 bytes. stdout was already pinned, but always after the
  error path had already printed.
- 2026-07-27: stdout pinned to UTF-8 so non-ASCII paths and `sql` rows
  survive a cp1252 console (suite-wide fix).
- 2026-07-06: Added initial documentation scaffold.
- 2026-07-11: v0.1.5 — test seeding now links a test that imports a
  package to the package's `__init__.py` and to the modules it names
  (`from pkg import mod` -> `pkg/mod.py`); previously only `pkg.py` was
  tried, so real packages produced no link at all and every consumer of
  the `tests` table (codediff risk flags, testmap, `rq untested`)
  reported false "untested" results (fixes known-issue
  `repoindex-package-module-tests-not-linked`). Function-level imports
  are still invisible to the extractor — a module imported only inside a
  test function stays unlinked. 57 tests.
- 2026-07-10: v0.1.4 — the JS/TS and Go extractors now track function-local
  bindings the way the Python one has since v0.1.2: calls through names
  bound in the enclosing function (params, receiver, `const`/`let`/`var`,
  `:=`/`var`, nested function declarations, catch/func-literal bindings)
  become `<dynamic>` instead of resolving to an unrelated repo-wide symbol
  of the same name. JS/TS also opens a shadow region for anonymous
  callbacks (`describe('x', () => {`). Binding collection is deliberately
  over-approximated — a downgraded ref stays `heuristic`; it can never
  create a false `resolved` (closes known-issue
  `repoindex-local-var-shadowing-resolved-ref` for all three languages).
  56 tests.
- 2026-07-10: v0.1.3 — `update` no longer wipes `testmap record`'s
  `source=coverage` rows when rebuilding derived tables: coverage links are
  recorded facts, not re-derivable from source, so they now persist until
  their test file changes or either endpoint file leaves the repo (built
  for testmap v0.1.0; see its ADR-002). 48 tests.
- 2026-07-09: Adopted stdlib-only extraction (ADR-007), matching xread/
  repomap/gitbrief's precedent, instead of the originally planned
  tree-sitter. Implemented `build`/`update`/`status`/`sql`, the
  `repoindex.extract` library, repo-wide reference resolution, test-link
  seeding, and Go structural `implements` detection. v0.1.0.
- 2026-07-10: v0.1.2 — Python calls through names bound in the enclosing
  function (local assignments, parameters, nested defs, `except`/`nonlocal`
  bindings) are now recorded as `<dynamic>` instead of resolving to an
  unrelated repo-wide symbol of the same name, and local assignments no
  longer produce read/write refs to a shadowed module-level variable (fixes
  known-issue `repoindex-local-var-shadowing-resolved-ref`; the JS/TS and Go
  heuristic extractors don't track locals, so the same class of phantom ref
  remains possible there). 46 tests.
- 2026-07-09: Review fixes (v0.1.1): JS/TS braces inside comment/string-only
  lines no longer corrupt the depth counter (previously hid every top-level
  symbol after the first commented brace); Python import-time code (module
  and class bodies, class decorators) now produces call/read refs, so
  module-level-only callees no longer look dead; Python whole-module imports
  (`import lib; lib.add()`) now resolve instead of staying heuristic.
