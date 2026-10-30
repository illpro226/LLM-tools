# repomap Status

Implemented (v0.6.5) and passing tests.

- `repomap.py` — single-file, stdlib-only CLI covering the PRD surface:
  DIR named once in the header, every path below relative to it
  (ADR-009), pruned tree (built-in skip list + `.gitignore` subset from DIR up to the repo root), per-file
  top-level symbol outlines with signatures and docstring/comment first
  lines, reference-count ranking (most-referenced files first), `--focus
  PATH` (outlines only that file or subtree; every other file collapses to
  `path [refs N] (K symbols)`, and the tree elsewhere goes shallower),
  runs of 3+ `test_*` functions collapsed to one counted line,
  `--max-tokens N` (bytes/4) degrading in order: fold fixture
  directories (`fixtures/ … (N files)`, announced), collapse
  deep tree levels, drop low-rank file outlines, drop signatures,
  tree-only, then cap entries listed per directory (ADR-008) so even a
  3,000-file flat directory fits. Never truncates mid-entry.
- Extraction (stdlib only — ADR-004 deviation from the planned
  tree-sitter): Python via `ast`; JS/TS and C/C++ via depth-tracking line
  scanners; Go and Rust via column-0 declaration patterns; other languages
  via a generic declaration regex. Non-Python extraction is
  top-level-only and heuristic by design; Python counts defs under
  module-level `if`/`try`/`with`, and files are read as `utf-8-sig`.
  The JS/TS scanner skips regex literals (a `/`
  after an operator, `(`, `,`, `=`, a keyword such as `return`, or at the
  start of a line, closed on the same line), so `/[{]/` no longer hides
  later symbols. Lines split on newlines only, so a form feed does not shift
  `path:line`. Each `.gitignore` is read as `utf-8-sig` with
  replacement, so a BOM or a latin-1 byte no longer drops a rule or
  raises. `--focus` is resolved against DIR: `./x`
  is normalized, an absolute path is made relative (outside DIR is an
  error), and the on-disk case is used.
- Ranking is the built-in identifier-occurrence counter only (computed
  through document frequency: the same scores as the pairwise count, in
  linear time), weighted by path class for the order (src 1.0, tests
  0.5, fixtures/testdata 0.25), so test data no longer outranks the
  code it tests. Non-src headers say so: `[refs 30, fixtures]`.
  Preferring
  `.repoindex/index.db` is deferred until repoindex pins its schema
  (ADR-005). The ranker function is the seam where it slots in.
- `--max-tokens` defaults to 3000 rather than unbounded (docs/decisions/0005);
  `--max-tokens 0` restores unbounded output.
- Tests: `tests/test_repomap.py` (46 tests) against the multi-language
  fixture repo in `tests/fixtures/repo/` (Python, TS, Go, Rust, C, Lua
  fallback, vendored/generated/gitignored dirs).

Not done / later: no packaging or PATH install story; `.gitignore` files
below DIR and negation patterns unsupported; JS/TS declarations must open
their brace on the same line; indented (module-nested) Go/Rust items and
Allman-style C prototypes split across lines are missed.
