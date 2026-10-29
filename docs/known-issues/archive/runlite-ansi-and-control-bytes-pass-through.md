# ISS — runlite passes ANSI escapes and control bytes through to its report

Status: open
Opened: 2026-10-29
Fixed: —
Severity: invariant violation (INVARIANTS.md § Output: "No ANSI")

## What broke

runlite copies problem lines and tail lines from the wrapped command's log
as they are, so raw ESC sequences and other C0 control bytes land in the report.

```
runlite -- python -c "print('\x1b[31mERROR: red failure\x1b[0m'); raise SystemExit(1)" | od -c | head -5
...
0000060   l   o   g       2   9       B   ]  \r  \n  \r  \n 033   [   3
0000100   1   m   E   R   R   O   R   :       r   e   d       f   a   i
```

Binary output does the same. With
`runlite -- python -c "import sys; sys.stdout.buffer.write(bytes(range(256))*20); sys.exit(1)"`,
the log tail holds raw `016 017 … 033` bytes.

Expected: the report is plain text. SGR/CSI sequences are stripped, and
other control bytes are dropped or escaped before a line is printed.

## Why

`main()` decodes the captured bytes with `errors="replace"`
(`tools/runlite/runlite.py:1420` area) and never sanitises them. Every
extractor and the tail print the decoded text verbatim.

## What changed

Nothing yet. Found in the 2026-10-29 audit. Colour also defeats the
extractors; see `runlite-colored-output-defeats-extractors.md`.

Resolved: decoded log (and trace input) stripped of ANSI CSI/OSC escapes and C0/C1 control bytes before parsing and printing; --full-log keeps raw bytes, runlite v0.7.2
