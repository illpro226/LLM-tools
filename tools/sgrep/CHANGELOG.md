# sgrep Changelog

- 2026-12-22: v0.8.2 — **`-c` was an argparse error**; `-c`/`--count` now mean
  `--counts-only` (known-issue sgrep-rejects-dash-c-count-flag).
  2 new tests (69 total).

- 2026-10-29: v0.8.1 — **`-e PATTERN` was an argparse error**, and it is
  the grep/rg reflex for a pattern that starts with `-`. `-e/--regexp`
  now sets the pattern (repeatable, any match), and every positional is then
  a PATH. `-e -foo` works as in grep. `sgrep -foo .` still fails, but the
  error now says `use -e PATTERN or -- PATTERN`. **A negative
  `--max-tokens` printed a one-row stub with exit 0**; it is now refused with
  exit 2 (`must be >= 0`), as in repomap v0.6.4. 6 new tests (67 total).
- 2026-10-29: v0.8.0 — caps now announce what they hid.
  **`--counts-only` dropped rows under the budget silently**; it now
  prints the `(+N more files with M matches)` marker the other modes use.
  **The per-file store cap (200 matches, 400 context lines) hid matches
  and context unannounced.** Past 200, a line opening a new cluster is
  still stored (up to 200 more), so a distinct line is no longer called
  "similar"; matches past both caps print `(+N more not examined ...)`.
  Context is kept for every stored match (bounded by 2*C each) instead of
  a flat 400-line cap. `--no-collapse` lifts the store cap like `--plain`,
  so `--no-collapse --max-tokens 0` lists every match. 6 new tests (61 total).
- 2026-10-29: v0.7.2 — **a match in a non-UTF-8 file printed as an empty
  line.** rg sends such lines as base64 `bytes`, and sgrep read only
  `text`. Lines (match and context) and paths are now decoded as UTF-8
  with replacement, so latin-1 `caf<0xE9> alpha` prints as `caf� alpha`. A non-UTF-8 path
  used to drop its matches entirely; it now shows, lossily.
  2 new tests (55 total).
- 2026-10-29: v0.7.1 — **an unrunnable `--rg` / `SGREP_RG` tracebacked
  with exit 1**, which sgrep documents as "no matches". A directory or a
  non-executable file now gives `sgrep: cannot run ripgrep (...): <reason>`
  and exit 2, like a missing binary. 2 new tests (53 total).
- 2026-10-09: v0.7.0 — fixes for three known issues, each pinned by a
  test that fails on v0.6.0.
  **Piped into `sort | uniq -c`, collapsed output gave wrong counts**: a
  13-line tally read 7, the fold marker and the file header counted as
  data rows. New `--plain` prints grep-style `path:line:text` rows, every
  match in path order, with no headers or markers. It keeps the default
  budget but refuses (exit 2) rather than drop a row, so a count is
  whole or absent; `--max-tokens 0` when piping a large result.
  Making output raw whenever stdout is not a TTY, as the issue proposed,
  would have switched collapsing off for every agent call, since an
  agent's stdout is always a pipe.
  **`--files-only` paths ended in `\r\n` on Windows**, so `$(sgrep ...)`
  kept a `\r` on every path but the last. stdout now writes `\n`.
  **A mistyped `.sgrep.toml` tracebacked or was misread**:
  `src = "high"` raised ValueError, and `generated = "dist/*"` became six
  one-character globs whose `*` matched everything. Both are now exit-2
  config errors. (The Windows reserved-name abort, filed 2026-09-26, was
  already fixed by v0.5.0's partial-failure handling; verified and
  archived.) 9 new tests (51 total).
- 2026-09-24: v0.6.0 — collapsing no longer hides distinct lines.
  A file with more than 5 matches showed at most 3 cluster representatives
  under a "(+N more similar)" footer, even when the rest were different
  lines and the output was far under budget: six distinct JSON keys showed
  three, hiding the one being searched for, and 30 different `def` lines
  showed two. Every cluster now gets a representative; size is left to the
  --max-tokens ladder, which still caps to 3/2/1 per file when the full set
  doesn't fit, so over-budget searches render as before. When that cap
  hides distinct lines the footer says `(+N more, D distinct)` instead of
  "similar", and one closing line points at --max-tokens / --no-collapse.
  (docs/known-issues/archive/sgrep-collapse-hides-distinct-json-keys.md)
- 2026-09-24: v0.5.0 — four fixes found by a suite review, each with a
  regression test that fails on v0.4.1.
  **The budget ladder was quadratic in matching files.** The file-count rung
  stepped down one file per full re-render, so a search matching 3,000
  files took 30 s to fit the default budget and one matching 20,000 took
  7 min 41 s. It is now a binary search (rendered size grows with every
  kept file, so it lands on the same answer — pinned against the old
  linear scan); the 20,000-file search takes 3 s. The counts-row floor now
  keeps a running byte count instead of re-measuring each candidate.
  **A full stderr pipe hung sgrep forever.** stderr was read only after
  stdout hit EOF; rg writes a line per unreadable path, and once that pipe
  filled rg blocked mid-write while sgrep waited on stdout. stderr now
  drains on a thread, and only the first 5 lines are quoted.
  **One bad path discarded every match.** rg exits 2 for any error — a
  mistyped path argument, one unreadable file — even when every other path
  searched fine, and sgrep raised on that exit code. Matches are now
  printed, the error goes to stderr, and the exit stays 2 (grep's
  convention).
  **`--files-only` dropped files silently.** Trimmed to fit the budget it
  printed the first N paths with no marker, so a 3,000-file result read as
  a 315-file one. It now ends with the digest's `(+N more files with M
  matches)` line. Also: `-n` is accepted and ignored (line numbers are
  always shown) instead of costing a round-trip as an argparse error —
  found by typing it from grep habit during the same review. 7 new tests
  (40 total).
- 2026-08-06: v0.4.1 — paths are normalized to forward slashes at ingest.
  `rg` echoes the separator of the path it was given, so on Windows a
  directory search printed `tools/sgrep\sgrep.py` while naming the file
  printed `tools/sgrep/sgrep.py`, and passing both put both forms in one
  output. Nothing broke — either spelling is valid input to `xread` — but
  a `path:line` reference is a stable identifier by INVARIANTS, and two
  references to one file must not compare unequal as strings. Normalizing
  at the parser (not the render sites) also makes the dict key canonical,
  so per-file counts and ranking can't split one file into two entries.
  Same class as archive/tokq-dir-backslash-paths-on-windows.md. 1 new test
  (33 total). Closes
  docs/known-issues/archive/sgrep-mixed-path-separators-on-windows.md.
- 2026-08-06: v0.4.0 — `-C` context lines no longer repeat the file path.
  They print as `  248-  text` under the `== path (N matches) ==` header
  that already names the file; match lines keep the full `path:line:` and
  stay followable with `xread`. This was not cosmetic. `savings_record.md`
  measured **193 of 297 credited calls printing more than the raw `rg`
  they replaced** — sgrep's one near-break-even tool despite being the
  most-called. The repeated prefix was the cause: with `-C 3` there are
  roughly six context lines per match, each paying the full path again,
  while `rg` on a single file prints no path at all. Measured on four
  representative searches, output fell 19,732 → 15,174 bytes (-23%) and
  a `-C 3` search that had been 573 bytes *worse* than `rg` became 1,752
  bytes better. 2 new tests (32 total), one pinning the saving and one
  pinning the invariant it must not break. INVARIANTS.md updated.
- 2026-08-06: v0.3.0 — `--no-collapse` shows every match line instead of one
  representative per near-identical cluster. Collapsing is right for
  orientation and wrong when the task is "edit each one of these 40 sites";
  without a way off it, the only complete list came from `cat FILE | grep`,
  which the guard hook denies. The flag widens the default, it does not
  defeat the budget: `--max-tokens` still caps matches per file, and says so
  (`(--no-collapse capped at N matches/file …)`). 2 new tests (30 total).
  Closes docs/known-issues/archive/guard-hook-cat-pipe-grep-inconsistent.md.
- 2026-07-31: v0.2.0 — `--max-tokens` now defaults to 1500 instead of unbounded
  (ADR-005, docs/decisions/0005-budgets-on-by-default.md); `--max-tokens 0`
  restores the old behaviour. Context reduction is announced
  (`(context reduced 3 -> 1 for --max-tokens N)`) so a trimmed excerpt is
  never mistaken for an absent one. 5 new tests (28 total).
  Also: stderr pinned to UTF-8 at entry alongside stdout — error messages
  carry the same non-ASCII punctuation as normal output, and on a cp1252
  console reached the caller as invalid UTF-8 bytes.
- 2026-07-27: v0.1.1 — stdout pinned to UTF-8 (`reconfigure(encoding=
  "utf-8")`) so matched lines round-trip byte-for-byte instead of losing
  non-ASCII characters to a cp1252 console default. 23 tests.
  Closes the sgrep half of
  docs/known-issues/non-ascii-output-mangled-on-windows.md.
- 2026-07-07: v0.1.0 — initial implementation: rg --json wrapper with
  grouped/deduplicated digest, count × path-class ranking with .sgrep.toml
  overrides, --files-only/--counts-only, --max-tokens reduction (context →
  matches per file → files), --rg/SGREP_RG binary resolution; 22 tests
  (canned JSON streams + real-rg end-to-end that skip when absent).
- 2026-07-06: Added initial documentation scaffold.
