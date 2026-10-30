# ISS — xread TS scanner: a `{` inside a regex literal swallows the rest of the file

Status: open
Severity: bug
Opened: 2026-10-29
Fixed: —

## What broke

A module-level regex literal containing a brace (`/\{/g`, common in template
and parser code) opens an unbalanced brace. The constant then spans to EOF and
every later declaration is nested under it.

```
$ printf 'const re = /\\{/g;\nexport function a() {\n  return 1;\n}\n' > r1.ts
$ python tools/xread/xread.py r1.ts --headings
r1.ts:1  constant re [1-4]
r1.ts:2    function a [2-4]
```

In a longer file (`const re = /\{/g;` on line 1 of a 25-line file) the outline
reads `constant re [1-25]` with every function and class indented under it, and
`--symbol re` prints the whole file. Expected: `constant re [1-1]`, with `a` at
the top level.

## Why

`_strip_ts_noise` blanks strings, template literals and comments but not regex
literals, so the brace counter sees the `{` in `/\{/`. Not verified: how
`/` division vs regex should be told apart (`const x = a / b; const y = "{";`
scans correctly today, because the `{` there is inside a string).

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: the TS scanner blanks regex literals like strings (operand-position `/`, closes at an unescaped `/` outside `[...]`, else division), xread v0.7.1
