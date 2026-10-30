# ISS — xread accepts nonsensical flags silently

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

Some flag values are accepted without complaint, where `--top 0` and
`--query '   '` already get usage errors:

```
$ printf 'def f():\n    pass\n' > a.py
$ python tools/xread/xread.py a.py --max-tokens -1        # negative budget: runs the ladder
xread: no mode given, showing --headings
a.py:1  function f [1-2]
$ python tools/xread/xread.py a.py --query ''             # empty query: falls back to --headings
xread: no mode given, showing --headings
a.py:1  function f [1-2]
$ python tools/xread/xread.py a.py --scope                # --scope without --lines: ignored
$ python tools/xread/xread.py a.py --lines 1-2 --top 2    # --top without --query: ignored
$ python tools/xread/xread.py a.py ./a.py --lines 1-2     # the same file twice prints it twice
```

On a one-heading markdown file, `--max-tokens -1` prints
`(… 0 more outline entries elided for --max-tokens -1)`.

Expected: a negative `--max-tokens` is a usage error. `--query ''` gets the same
`empty --query` error as `'   '`. `--scope` and `--top` without their mode are
usage errors, or at least a stderr note. A path that resolves to the same file
twice is read once.

## Why

argparse `type=int` with no range check. `if args.query` treats `''` as
"no mode". The modifier flags are not checked against the mode.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: negative `--max-tokens`, empty `--query`, `--scope` without `--lines` and `--top` without `--query` are argparse usage errors (exit 2, same messages as structo); two spellings of one file are read once, xread v0.8.1
