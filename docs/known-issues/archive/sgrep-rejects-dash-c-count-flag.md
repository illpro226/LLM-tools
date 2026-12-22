# ISS — sgrep rejects grep's `-c` (count) flag

**RESOLVED 2026-12-22 (sgrep v0.8.2).** `-c` and `--count` are `--counts-only`.

Status: fixed
Opened: 2026-10-29
Fixed: 2026-12-22
Severity: papercut (dogfooding friction)

## What broke

```
$ some-cmd | sgrep -c "pattern" -
sgrep: error: unrecognized arguments: -c
```

Hit twice during the fix3-misc session while counting lines in piped output.
`-c` is the same kind of grep reflex as `-n` (accepted and ignored) and `-e`
(accepted since v0.8.1). `--counts-only` is the nearest equivalent.

Expected: `-c` maps to `--counts-only`, or the usage error names
`--counts-only`.

## Why

No `-c` option is defined.

## What changed

`-c`/`--count` added as aliases. Filed from the fix3-misc session.
