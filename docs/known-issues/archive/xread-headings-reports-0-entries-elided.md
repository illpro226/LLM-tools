# ISS — xread `--headings` announces "0 more outline entries elided"

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

When the outline is over budget but nothing can be dropped, the last rung
still appends an elision note, claiming a degradation that did not happen.

```
$ printf '# T\n\nbody\n' > doc.md
$ python tools/xread/xread.py doc.md --headings --max-tokens 1
doc.md:1  # T
(… 0 more outline entries elided for --max-tokens 1)
```

Expected: the outline alone (it is already the floor), or no note when the
count is 0. A "0 more" note makes the caller wonder what went missing.

## Why

`cmd_headings`'s final rung always returns `top[:k] + [elided(len(entries) - k)]`.
It keeps at least one entry and never checks for `n == 0`.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: the last rung returns the outline alone when nothing was dropped, xread v0.8.1
