# ISS — `tokq lint` reports the sniff-window size as a file's "max line"

Status: open
Opened: 2026-10-29
Fixed: —
Severity: papercut

## What broke

A 10 MB single-line file is reported with a max line of 65536 chars:

```
python -c "open('big.txt','w').write('word '*2_000_000)"
tokq lint big.txt
MINIFIED     big.txt  (2702703 tokens) — minified/bundled (max line 65536 chars); ...
```

The real line is 10,000,000 chars long. 65536 is `SAMPLE_BYTES`, and it
counts bytes, not chars.

Expected: the message says what was measured, e.g. `max line ≥65536 bytes
(first 64 KB sampled)`, or it measures the real line.

## Why

`_lint_file` (`tools/tokq/tokq.py:319-331`) reads `SAMPLE_BYTES` and
computes `max(len(l) for l in sample.splitlines())` over that sample.

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: the message says bytes, and a line cut off by the sniff window reads `max line >=65536 bytes; first 64 KB sampled`; tokq v0.2.1
