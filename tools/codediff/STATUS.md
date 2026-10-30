# codediff Status

Implemented (v0.7.1, 2026-10-30). Single-file CLI (`codediff.py`) with 112
tests in `tests/` against scripted temp repos (built once per session
and copied; codediff runs in-process except two entry-point tests); requires `git` and the
sibling `repoindex` package (`repoindex.extract`). Python, JS/TS, Go and Rust (symbols only)
covered by fixtures; JS/TS/Go one-line spans from repoindex are widened
to the closing brace.

- `--max-tokens` defaults to 3000 rather than unbounded (ADR-007,
  docs/decisions/0005). `--json` is always full — a truncated payload is
  not parseable — and `--max-tokens 0` restores unbounded text output.
  Reduced rungs name at most 5 unanalyzed files (`… (+N more)`), so the
  floor stays bounded on a diff full of assets. Before the counts-only
  floor, a rung keeps the largest per-section head that fits, with a
  `(… N more)` tail.
- A Python docstring-only edit is Mechanical (`~ f()  docstring changed`),
  not Behavior. In a repo with no commits the default and `--staged`
  targets diff against the empty tree.
- Python signatures are read with string-aware comment stripping (a `#`
  in `color="#fff"` is not a comment), both sides drop a UTF-8 BOM before
  parsing, and files under `test/` and `__tests__/` count as tests.
- "formatting/comment-only" for JS/TS/Go comes from a literal-aware
  scanner: a `//` inside a string, template or regex is text. A change
  outside every extracted symbol reports `~ module-level code changed`.
- Blob contents for both sides come from one `git cat-file --batch`, so
  the git process count does not grow with the file count (1500 files:
  ~10 s, was ~230 s). Moved symbols and sections are reported, and a
  changed file never summarizes as nothing.
- Sources split on newlines only, so a form feed or U+2028 cannot
  shift ast's line numbers off the lines they index.
- Paths come from `-z` git output, so spaces, quotes and tabs survive, and
  a rename counts only its own changed lines in the unanalyzed share.
- git discovery is bounded by `GIT_CEILING_DIRECTORIES`, defaulted to
  `$HOME` (ADR-008); `CODEDIFF_NO_CEILING=1` overrides (`0`, `false`,
  `no`, `off` and empty leave the ceiling on). When the ceiling hides a repo
  at `$HOME`, the error names the escape hatch.
- Markdown gets a structural pass rather than being skipped (ADR-009):
  heading deltas, body movement, and fenced-code changes, reported in a
  `Doc changes` section. Anything still unanalyzed is reported as a
  share of the change, in text and as `unanalyzed_share` in `--json`.
