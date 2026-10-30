# ISS — every JS/TS/Go symbol is stored with line_end == line_start

Status: open
Opened: 2026-10-29
Fixed: —
Severity: bug. It surfaces in codediff, which reports a JS/Go function-body
edit as "module-level code changed".

## What broke

Across this repo's own `tools/` and `archive/` trees, no JS, TS or Go
symbol has a span longer than one line:

```
# in a copy of tools/ + archive/ with `repoindex build` run
repoindex sql "select f.language, s.kind, sum(s.line_end=s.line_start) same, count(*) n
               from symbols s join files f on f.path=s.file group by 1,2"
go          func       8     8
go          method     3     3
go          struct     3     3
javascript  func       3     3
python      func       0     1104
typescript  class      4     4
typescript  func       8     8
typescript  method     4     4
```

codediff consumes `extract()` spans (`line_start <= ref.line <= line_end`,
`tools/codediff/codediff.py:379`, `:718`). It shows the symptom:

```
# m.js: export function compute(x) {\n  const y = x * 2;\n  return y + 1;\n}
# m.go: same in Go; m.py: same in Python; commit, then change `x * 2` -> `x * 3` in all three
codediff
Behavior changes
  ~ module-level code changed  m.go:4
  ~ module-level code changed  m.js:2
  ~ compute()  2 → 3           m.py:1
```

Expected: JS/TS/Go symbols get their real closing-brace line, as Python's
do, so a body edit is attributed to `compute()`/`Compute()`.

## Why

The JS/TS scanner creates every symbol with `line_start=i, line_end=i`
(`tools/repoindex/repoindex/extract.py:556`, `:573`, `:587`) and never
extends it. A brace-tracking stack that sets `line_end` does exist at
`extract.py:950-975`, but per the table above it does not take effect for
Go funcs either. Not verified: which scanner that stack belongs to.

## What changed

Nothing yet. Found in the 2026-10-29 audit (repoindex slice). The codediff
symptom was not filed separately.

Resolved: brace-depth span tracking for JS/TS (closing brace, or `;` when no body brace) and Go (combined {}/() depth back to 0), over code with strings/comments/template and regex literals (JS) and runes/raw strings (Go) stripped; codediff now reports `compute()  2 → 3` for the repro, repoindex v0.1.12
