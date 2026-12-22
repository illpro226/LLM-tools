# xread Changelog

- 2026-12-22: v0.8.3 - **Output lines end in `\n` on Windows too**; each
  used to end in `\r\n`, one wasted token a line
  (known-issue mcp-text-content-carries-crlf-on-windows).
  1 new test (97 total).

- 2026-10-30: v0.8.2 - **a `/` after a string or regex literal is a
  division.** The literal was dropped before the regex check, so in
  `y = "8" / 2; z = {a: 1 / 3};` the `/` after `=` opened a regex that ate
  `{a: 1 /`, the `}` stayed, and the enclosing function's span ended a line
  early. `instanceof` now permits a regex, as in the other copies. The four JS/TS scanner copies (xread, repomap, repoindex, codediff) are now checked against one corpus by `conformance/` (ADR 0012).
  1 new test (96 total).

- 2026-10-29: v0.8.1 - wave-3 papercuts. **Flags:** a negative
  `--max-tokens`, `--query ''` (as `'   '` already was), `--scope` without
  `--lines` and `--top` without `--query` are usage errors (exit 2, the
  same messages as structo) instead of running the ladder, falling back to
  `--headings` or being ignored; `a.py ./a.py` reads the file once.
  **Binary files:** a NUL byte in the first 8 KiB exits 2 with
  `xread: PATH looks binary; no text to show` (structo's sniff) rather
  than serving U+FFFD junk. **`--headings`:** when the outline is already
  the floor, no `(… 0 more outline entries elided …)` note. 13 new tests
  (95 total).

- 2026-10-29: v0.8.0 - **Partial failures no longer discard what resolved.**
  One file that did not parse ended a multi-file call (`xread a.py
  latin1.py --symbol f` printed nothing, though `f` is in `a.py`), and the
  error named no file: `python parse error: invalid character '�'
  (<unknown>, line 1)`. One missing `--symbol` likewise threw away every
  name that was found. Now, as sgrep does: the results print, each failure
  follows on stderr as `xread: PATH: python parse error (line N): ...` or
  `xread: symbol not found: NAME`, and the exit is 2. `--headings` puts a
  failed file's error inline in its place in the outline. A file that is
  not valid UTF-8 says so with the line of the first bad byte instead of
  reporting the U+FFFD that decoding substituted. `--lines`/`--query` still
  serve such a file's text and only note the parse error. When nothing at
  all resolves the call fails as before. 2 new tests (82 total)
  (known-issues xread-one-unparseable-file-aborts-multi-file-call,
  xread-one-missing-symbol-discards-the-found-ones).
- 2026-10-29: v0.7.3 - **Markdown: `#` lines in front matter and HTML
  comments were headings, and setext headings were not.** A YAML comment in
  Jekyll/Hugo front matter became the file's top heading, pushing every real
  section a level deeper. `parse_markdown` now skips a `---`/`+++` front
  matter block that opens on line 1 and closes, skips `<!-- ... -->`
  comments, and reads `Title` over `===`/`---` as an h1/h2 (a `---` after a
  blank line stays a thematic break). 1 new test (80 total) (known-issue
  xread-markdown-front-matter-comments-read-as-headings).
- 2026-10-29: v0.7.2 - **JS/TS `#private` methods and anonymous default
  exports were invisible.** `#priv() {}` failed the method pattern (no `#`
  allowed), and `export default function () {}` / `export default class
  {}` had no name to capture, so neither reached the outline or `--symbol`.
  Method and field-arrow names may now start with `#`, and an anonymous
  default export is named `default`. `export default class extends Base`
  is no longer misnamed `extends`. 1 new test (79 total) (known-issue
  xread-ts-misses-private-methods-and-default-exports).
- 2026-10-29: v0.7.1 - **A `{` in a JS/TS regex literal swallowed the rest of
  the file.** `const re = /\{/g;` opened an unbalanced brace, so the constant
  spanned to EOF and every later declaration nested under it. The scanner now
  blanks regex literals like strings: a `/` is a regex where an operand is
  expected (line start, after `(,=:[!&|?{};+-*%~^`, or after `return`/`typeof`/
  `case`/... keywords), ends at the next unescaped `/` outside a `[...]` class
  plus flags, and is a division if the line has no closing `/`. 1 new test
  (78 total) (known-issue xread-ts-regex-literal-brace-swallows-file).
- 2026-10-21: v0.7.0 - **`--symbol` reads Rust.** `.rs` files had no parser, so
  `xread FILE.rs --symbol NAME` refused with `unsupported file type` and a 30 KB
  file could only be read in two calls (sgrep, then Read). `parse_rust` finds
  fn/struct/enum/trait/union/mod/type/const/static/macro_rules! and impl-block
  methods (`Type.method`, an `impl Trait for Type` belongs to `Type`), attaches
  doc comments and `#[attrs]`, and ends braceless items (`struct P;`, consts,
  trait signatures) at their `;`. Char literals, lifetimes, raw strings and
  nested block comments no longer move a span end. 6 new tests (77 total)
  (known-issue xread-symbol-and-codediff-skip-rust).
- 2026-10-09: v0.6.0 — fixes for four known issues, each pinned by a test
  that fails on v0.5.0.
  **TypeScript module constants were not symbols.** The 2026-09-11
  constants fix stopped at Python, so `export const LIST_CONFIG = {...}`,
  a multi-line array, `new Set([...])` and `cache(async () => ...)` all
  answered `symbol not found`. Module-level `const`/`let`/`var` are now
  `constant` symbols with their doc comment, and a span waits for its
  `(`/`[` as well as its braces. Locals inside a body are not symbols.
  **Excerpts were one line off after a form feed or U+2028.**
  `str.splitlines()` breaks on those; ast and git do not. Lines now split
  on newlines only.
  **`## Usage ##` was named `Usage ##`**, so `--symbol Usage` missed it.
  The optional closing `#` run is dropped, as codediff already did.
  **Empty results printed nothing with exit 0.** A `--query` miss now
  prints `no blocks match "X" in FILE` and exits 1; `--headings` on a
  file with no symbols says so; `--top 0`/`-1` is a usage error instead
  of silently dropping blocks. 10 new tests (71 total).
- 2026-09-24: v0.5.0 - fixes from a suite review, each pinned by a test
  that fails on v0.4.2.
  **Conditional definitions were invisible.** Only direct children of the
  module and of classes were visited, so `def` and constants under
  `if sys.platform ...`, `try: ... except ImportError:` or `with` blocks
  were missing from `--headings` and `--symbol` said "not found". Those
  bodies are now walked with the enclosing prefix; both branches of a
  platform split are returned.
  **A UTF-8 BOM broke the file.** `ast.parse` rejects U+FEFF, so every mode
  on a BOM-prefixed Python file failed with a parse error, and a JS
  declaration on line 1 hid behind it. Files are read as `utf-8-sig`.
  **JS/TS spans ended early after a multi-line template literal.** The line
  holding the closing backtick was skipped whole, so a `{` after it (as in
  `` `).then(() => { ``) never opened and the enclosing function's span was
  cut short. The rest of that line is now scanned.
  **An over-budget outline lost the back half of the file.** `--headings`
  cut the list at the budget; a caller could not know what it never saw.
  It now hides the deepest entries first (announced, naming
  `--max-tokens`), so every top-level symbol survives, and truncates the
  top level only as the last rung.
  Smaller: `--lines 0-N` printed a header over nothing (now read as line
  1); a directory argument reported Windows' "Permission denied" (now "is
  a directory"); markdown fences follow CommonMark, so a ```` block that
  shows a ``` block no longer closes early and turns its `#` lines into
  headings; `… 1 line elided …` is singular. 9 new tests (61 total; STATUS
  had drifted to 41).
- 2026-09-11: v0.4.2 - `--symbol` and `--headings` now see module-level
  constants in Python files, not just functions and classes. These are a
  file's configuration surface - rule regexes, tunables, extension sets -
  and the names an agent arrives with from a traceback or a grep hit, so
  `--symbol _EXEC_QUOTED_RE` failing was the cheapest lookup missing at
  exactly the moment it was wanted; the fallback was sgrep for a line
  number plus a `--lines` range guessed wide enough to catch the whole
  assignment. Spans cover a multi-line right-hand side and pull in an
  attached comment above, the same way functions already do. Tuple
  unpacking binds each name; annotated assignments are included. Top-level
  only - locals, class attributes and attribute targets (`obj.x = 1`) are
  excluded, since they are not API and would bury the outline. The JS/TS
  scanner already picked up `const NAME = ...` by accident, so this also
  closes an inconsistency between the two parsers.
  See docs/known-issues/archive/xread-symbol-misses-module-level-constants.md.

- 2026-09-11: v0.4.1 - a bare `xread FILE` with no mode flag now defaults to
  `--headings` instead of erroring, announcing the choice on stderr
  (`xread: no mode given, showing --headings`) so it stays discoverable.
  Naming a file and asking to see it is the first call a reader makes -
  before they have a symbol name to ask for - and it was the one call that
  returned usage text instead of content, costing a round-trip to learn
  what the outline would have shown. `--headings` is the bounded answer to
  that request, and the root CLAUDE.md already calls it "the cheap first
  move on an unfamiliar file", so the guidance named the default the CLI
  didn't implement. Mutual exclusion among explicit modes is unchanged: two
  modes is still an error, now worded "at most one ... may be given".
  See docs/known-issues/xread-bare-file-call-errors-instead-of-defaulting.md.

- 2026-08-06: v0.4.0 - `--headings` outlines code files, not just markdown.
  It prints one line per symbol with its kind and span
  (`sgrep.py:217  function render [217-265]`), nesting carried by
  indentation rather than a repeated qualified name. This closed a gap
  between two tools that each deflected to the other: `xread --headings`
  said "use repomap for code outlines" and `repomap` accepts only
  directories, so there was no way to ask "what's in this file?" for a
  code file - which is the precondition for `--symbol`, since you can't
  name a symbol you haven't seen yet. The workaround was to `repomap` the
  parent directory, which ranks and collapses across siblings and charges
  for every other file in it. The span is what makes the listing
  actionable: it says what a follow-up `--symbol` will cost before you
  spend it. A file xread has no parser for still exits 2, now naming the
  languages it does parse. 3 new tests (41 total), one asserting every
  name the outline prints resolves as a `--symbol` argument. Closes
  docs/known-issues/archive/no-way-to-outline-one-code-file.md.

- 2026-07-31: v0.3.0 — `--max-tokens` now defaults to 2000 instead of unbounded
  (ADR-005, docs/decisions/0005-budgets-on-by-default.md); `--max-tokens 0`
  restores the old behaviour. Fixed: a sole region with no blank line to
  trim at was dropped whole, returning only a `(dropped for --max-tokens)`
  note; it now halves toward its head until it fits. 4 new tests
  (39 total).
  Also: stderr pinned to UTF-8 at entry alongside stdout — error messages
  carry the same non-ASCII punctuation as normal output, and on a cp1252
  console reached the caller as invalid UTF-8 bytes.
- 2026-07-27: v0.2.1 — stdout pinned to UTF-8 so excerpted source keeps its
  non-ASCII characters on Windows (same fix as sgrep/repomap/gitbrief).
- 2026-07-17: v0.2.0 — Prisma schema support for `--symbol`: flat block
  scanner for `model|enum|type|view|generator|datasource NAME { ... }`
  with attached `//` comments; strings are stripped before comments so
  braces in defaults and `//` in datasource URLs don't derail spans (fixes
  known-issue `xread-symbol-no-prisma-support`). Query mode: a returned
  markdown region that starts at a heading now pulls in the immediately
  preceding same-level sibling section when it is short (≤ 20 lines) and
  carries a fenced block — fenced payloads are nearly opaque to keyword
  scoring, so the envelope above the section that matched was being
  dropped (fixes known-issue `xread-query-misses-adjacent-code-block`);
  prose siblings still score on their own merits. 35 tests.

- 2026-07-11: v0.1.1 — query mode: blocks are clamped at the next
  top-level symbol so nested markdown sections tile the file instead of
  the H1 span (whole document) competing with — and swallowing — the
  specific subsection a query targets (fixes known-issue
  `xread-query-returns-whole-markdown-file`); scoring now weights by
  whole-word keyword coverage, so a block containing every query word
  outranks one repeating a single common word or matching only inside
  longer words ("building" is not a hit for "build"; substring hits still
  count toward volume, keeping partial-word queries working). No-op for
  code files, whose top-level spans never overlap. 30 tests.
- 2026-07-07: v0.1.0 — initial implementation: symbol/lines+scope/query
  modes for Python and JS/TS, markdown mode (`--headings`, section
  extraction via `--symbol`), region merging with elision markers,
  `--max-tokens` budget; stdlib-only parsers (ADR-004); 27 fixture-based
  tests.
- 2026-07-06: Added initial documentation scaffold.
