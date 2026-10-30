# ISS — xread TS scanner misses `#private` methods and anonymous default exports

Status: open
Severity: papercut
Opened: 2026-10-29
Fixed: —

## What broke

```
$ printf 'class K {\n  #priv() { return 3; }\n}\nexport default function () {\n  return 3;\n}\n' > r4.ts
$ python tools/xread/xread.py r4.ts --headings
r4.ts:1  class K [1-3]
```

Expected: `method #priv [2-2]` under `K`, and a `default` function entry for
lines 4-6. Neither can be reached with `--symbol` today. `static`, `get` and
`async *gen()` methods are found.

## Why

Not verified. `_TS_METHOD` presumably requires an identifier-start character
(so not `#`), and `_TS_DECLS` requires a name after `function`.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: TS method names may start with `#`; anonymous default exports are named `default`, xread v0.7.2
