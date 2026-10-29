# repoindex Status

Implemented (v0.1.14) and passing tests.

- `repoindex/` — importable package: `extract.py` (pure, filesystem-free
  `extract(path, source, lang=None) -> ExtractedFile`, ADR-006), `resolve.py`
  (repo-wide reference resolution, test-relationship seeding, Go structural
  `implements`), `db.py` (SQLite schema/writer/reconstruction), `walk.py`
  (repo file discovery + `.gitignore` housekeeping), `cli.py` (`build`,
  `update`, `status`, `sql`). `repoindex.py` at the tool root is the thin
  entry point (`python repoindex.py build`).
- Stdlib parsers only, no tree-sitter (ADR-007, matching xread/repomap/
  gitbrief's precedent): Python via `ast` (exact spans, deterministic
  qualnames `path::Class.method`); JS/TS and Go via brace/column-0 line
  scanners adapted from xread/repomap.
- Schema: `files`, `symbols`, `refs` (call/read/write/type-use,
  confidence resolved/heuristic — ADR-003), `imports`, `inherits`,
  `implements` (JS/TS `implements` keyword and Python ABC-derived bases are
  `confidence=resolved`; Go's structural, method-set-only satisfaction check
  is always `confidence=heuristic`), `tests` (source: convention/import
  seeded here; testmap writes `source=coverage` rows into the same table,
  and `update` preserves them when rebuilding derived rows), plus an
  internal `go_iface_methods` table so Go interfaces survive incremental
  updates without full re-parses, and `parse_errors` (file, error) for
  files indexed with no symbols because they could not be parsed.
- Resolution: imports + same-file/same-package name matching, with a
  repo-wide basename fallback for Python cross-directory imports that don't
  resolve directory-relatively. Unresolved/dynamic/ambiguous refs are kept
  with `confidence=heuristic`, never dropped.
- `update` re-extracts only changed files (mtime, then content-hash
  short-circuit); unchanged files are reconstructed from the DB (not
  re-parsed) to feed the repo-wide resolve/test-seed/Go-implements passes;
  everything commits in one transaction.
- `sql` is read-only (`mode=ro` on a percent-quoted URI + a
  write-statement pre-check) and prints an aligned table with no trailing
  whitespace (multi-line cells are measured per line); on a corrupt or emptied index
  it says to run `repoindex build`; `status` reports freshness and per-language
  file/symbol counts.
- Discovery prunes `.gitignore`d directories (not just matching files),
  tolerates a non-utf-8 or BOM'd `.gitignore`, and reads sources as
  `utf-8-sig`. The JS/TS scanner carries a multi-line template literal
  across lines, and lines split on newlines only (a form feed does not
  shift line numbers).
- JS/TS and Go symbols carry their real `line_start`..`line_end` (the
  closing brace, or the `;` of a brace-less declaration), from brace
  counting over code with strings, comments, template literals, regex
  literals (JS) and runes/raw strings (Go) removed.
- Tests: `tests/test_repoindex.py` (93 tests) against a shared fixture repo
  (`tests/fixtures/repo/`) covering every relationship kind — a call cycle,
  an import cycle (`py/cyc_a.py` <-> `py/cyc_b.py`, added for `rq findcycles`),
  a dynamic/getattr call, an ambiguous bare name, reads/writes, a resolvable
  type-use, a 3-deep inheritance chain, an ABC/interface implementation, a
  Go structural implementation, import- and convention-linked tests, and a
  dead symbol — plus incremental-update (parse-spy, hash short-circuit,
  one-transaction), `.gitignore` housekeeping, and determinism.

Not done / later: Rust/C++ extractors (Later milestone per ROADMAP.md);
JS/TS and Go call refs never see through a receiver (`obj.method()` is
always heuristic — no type inference); inherits/implements store the raw
parent/interface name rather than a resolved qualname; a dotted whole-module
import (`import a.b`) still resolves only with an alias; Python ABCs
imported from another file register as `inherits`, not `implements`
(abstractness is only detected same-file); bare-name decorators
(`@register` without a call) produce no ref.
