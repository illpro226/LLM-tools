# ISS — a `{` inside a JS/TS regex literal hides every later top-level symbol

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: papercut (heuristic scanner; not among the misses listed in ADR-004)

## What broke

```
$ printf 'export function first() {}\nconst r = /[{]/;\nexport function third() {}\n' > t.ts
$ repomap . --max-tokens 0 | tail -3
t.ts  [refs 0]
  t.ts:1 export function first() {}
```

`third` is missing, along with every later declaration in the file. Any
unbalanced brace in a regex has this effect, for example `/\{/g` or `/[{]/`,
which escaping and templating code commonly uses. A balanced quantifier such as
`/^[a-z]{2,8}$/` is harmless.

Expected: `third` is listed. Treating a `/…/` regex literal like a string in
`_strip_c_noise` (a `/` after an operator, `(`, `,`, `=` or the start of the line)
would cover the common cases.

## Why

`_strip_c_noise` (`tools/repomap/repomap.py:185`) strips strings and
comments but not regex literals. The `{` is counted, depth stays at 1, and
`extract_ts` recognizes declarations only at depth 0. DECISIONS ADR-004
lists the scanner's known misses (indented nested items, multi-line heads).
This miss is not listed, and it is worse than those because it loses the rest
of the file silently, not one item.

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: the JS/TS scanner strips same-line regex literals after an operator, opening punctuation, a keyword or line start (C unchanged); pinned by test_ts_regex_literal_brace_does_not_hide_later_symbols, repomap v0.6.3. xread has its own copy of the scanner.
