# ISS — xread: one missing `--symbol` discards every symbol that was found

Status: open
Severity: papercut
Opened: 2026-10-29
Fixed: —

## What broke

`--symbol` is repeatable, but a single miss prints nothing for the hits.

```
$ printf 'def f():\n    pass\n' > a.py
$ python tools/xread/xread.py a.py --symbol nope --symbol f
xread: symbol not found: nope
[exit 2]
```

Expected: `f` printed, plus `symbol not found: nope` (with a nonzero exit if
that is the convention). The caller now needs a second round-trip to get the
symbol it named correctly.

## Why

`resolve_symbols` raises `XreadError` on the first name with no match.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: found symbols print, each miss follows on stderr as `xread: symbol not found: NAME`, exit 2, xread v0.8.0
