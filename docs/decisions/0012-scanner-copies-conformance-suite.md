# 0012 — Duplicated scanners stay copies, held together by a conformance suite

Status: accepted
Date: 2026-10-30

## Context

The JS/TS noise scanner (strings, comments, template and regex literals) has
four copies: `xread._strip_ts_noise`, `repomap._strip_c_noise`,
`repoindex.extract._strip_js_noise`, and codediff's `_code_skeleton` /
`_brace_end` / `_literal_end`. In the 2026-10-29 round each copy got its own
regex-literal fix, and the four fixes did not match. A comparison on
2026-10-30 found 11 inputs where they disagreed: `<`/`>` permitted a regex in
two copies and not the others (JSX `</p>{x}` lost a brace), `instanceof` in
one, a `/` after a string literal opened a regex in three (`"8" / 2 ... 1 / 3`
ate a brace), and codediff's `_brace_end` did not know regexes at all.

Two ways to stop the drift:

- (a) one shared module that the tools import or vendor;
- (b) keep the copies, and add a test that runs all of them on one corpus.

## Decision

(b). Every tool is a standalone CLI, single-file except `repoindex`
(AGENTS.md, Boundaries), and is installed on PATH by copying or shimming one
file. Importing a shared module breaks that. Vendoring keeps it, but then it
is a copy plus a sync step, and the sync step is what failed.

`conformance/test_js_scanners.py` loads each tool's own scanner and compares
two views of every fixture: the code left after literals and comments are
removed, and the line where the first block closes. `scripts/test_all.py` runs
it as a suite next to `mcp/`. Differences that are accepted go in
`KNOWN_DIVERGENT` as strict xfails, so a fix that removes one shows up as an
XPASS.

## Consequences

- A change to one scanner copy that the others do not get fails
  `test_all.py`. The fix is to change all four, or to record the difference
  in `KNOWN_DIVERGENT` with the reason.
- New duplicated code (the Rust scanner, now in xread and repoindex) can get
  a suite in `conformance/` in the same way.
- codediff's `_code_skeleton` has a `literals=False` parameter so that the
  suite can see its view.
