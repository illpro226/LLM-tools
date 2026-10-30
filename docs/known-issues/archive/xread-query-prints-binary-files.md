# ISS — xread `--query`/`--lines` print binary files as replacement-character junk

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

```
$ printf '\x00\x01\x02binary\xff\xfe' > bin.dat
$ python tools/xread/xread.py bin.dat --query binary
== bin.dat:1-1 ==
 binary��
[exit 0]
```

`structo` refuses the same file (`bin.dat looks binary; no structure to
report`, exit 2). xread decodes with `errors="replace"` and serves NULs and
U+FFFD into context. On a real binary (an image, a `.pyc`) this is pure token
waste.

Expected: `xread: bin.dat looks binary` with exit 2, using the same NUL-byte
sniff structo already has.

## Why

`load()` has no binary check.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: a NUL byte in the first 8 KiB exits 2 with `PATH looks binary; no text to show` in every mode, xread v0.8.1
