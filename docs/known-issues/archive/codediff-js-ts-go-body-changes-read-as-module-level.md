# ISS — codediff reports every JS/TS/Go function-body edit as "module-level code changed"

Status: resolved
Severity: bug
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

A one-token edit inside a named, exported function is reported as if it
were outside every symbol:

```
// web.ts, committed
export function greet(name: string): string {
  return "hi " + name;
}
export class Box {
  open(): void {
    console.log("open");
  }
}
```

```
$ # change "hi " to "hello " and commit
$ codediff --no-update HEAD~1..HEAD
codediff: HEAD vs HEAD~1 (1 file)

Behavior changes
  ~ module-level code changed  web.ts:2

$ # change console.log("open") to console.log("opened") and commit
Behavior changes
  ~ module-level code changed  web.ts:7
```

Go gives the same result. With `func Add(a int, b int) int { return a + b }`
spread over three lines, changing the body gives
`~ module-level code changed  util.go:4`. A Python body edit in the same
position gives `~ alpha()  body changed`, which names the function.

Expected: `~ greet()  body changed  web.ts:1`, `~ Box.open()  body changed`,
`~ Add()  body changed`. Signature changes are already attributed
correctly, because they fall on the declaration line.

## Why

codediff attributes changed lines to symbols by their
`line_start..line_end` span from `repoindex.extract`. For JS/TS and Go,
the extractor returns `line_end == line_start` for every function, class
and method, so a body line is never inside any span:

```
web.ts  Symbol(qualname='web.ts::greet',    line_start=1, line_end=1)
web.ts  Symbol(qualname='web.ts::Box',      line_start=5, line_end=5)
web.ts  Symbol(qualname='web.ts::Box.open', line_start=6, line_end=6)
util.go Symbol(qualname='util.go::Add',     line_start=3, line_end=3)
lib.py  Symbol(qualname='lib.py::alpha',    line_start=4, line_end=6)   # Python is fine
lib.rs  Symbol(qualname='lib.rs::area',     line_start=1, line_end=3)   # Rust is fine
```

The root cause is in repoindex's JS/Go extractors, but the visible defect
is codediff's: its two claimed-supported languages lose all body
attribution. No codediff fixture covers a JS/TS or Go body-only edit,
which is how this went unnoticed.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: codediff widens a one-line JS/TS/Go span to the declaration's closing brace (`_fix_spans`/`_brace_end`), so body edits report as `~ greet()`, `~ Box.open()`, `~ Add()`; the root cause stays in repoindex (repoindex-js-ts-go-symbol-spans-are-one-line) and the widening is skipped once repoindex returns real spans; regression test `test_brace_language_body_edit_names_its_symbol`, codediff v0.6.6.
