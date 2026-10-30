# ISS — sgrep rejects grep's `-c` (count) flag

Status: open
Opened: 2026-10-29
Fixed: —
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

Nothing yet. Filed from the fix3-misc session.
