# ISS — the generic extractor reports non-error lines as problems on a failing run

Status: open
Opened: 2026-10-29
Fixed: —
Severity: bug

## What broke

On a non-zero exit, any line that contains `error`, `fail`, `assert` etc.
*as a substring* becomes a problem. That includes "0 errors", "failover"
and "assertions enabled". Meanwhile the real cause lands only in the tail.

```
runlite -- python -c "
print('Checking error-handling module ... ok')
print('Configured failover: enabled')
print('Summary: 42 passed, 0 failed, 0 errors, no warnings')
print('assertions enabled')
print('cp: cannot stat \'build/app.bin\': No such file or directory')
raise SystemExit(1)"

# runlite: exit 1 in 0.07s (generic) 4 problems [log 202 B]

Checking error-handling module ... ok

Configured failover: enabled

Summary: 42 passed, 0 failed, 0 errors, no warnings

assertions enabled

log tail (last 5 lines, 4 repeating the problems above omitted)
  cp: cannot stat 'build/app.bin': No such file or directory
```

Expected: none of the first four lines is a problem. Under a tight budget,
false positives push the real failure out, because only the first problem
prints in full.

## Why

`_ERRORISH` (`tools/runlite/runlite.py:379`) is
`error|fail|fatal|exception|traceback|panic|assert|warning` with no word
boundaries and no negation guard. `_WARNISH` (line 485) already guards
`0 `/`no ` with lookbehinds, so the inconsistency is in-file. (The archived
`runlite-generic-reports-problems-on-a-passing-run` covered exit 0 only.)

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: generic keywords match as whole words, not after "0 "/"no ", with CamelCase suffixes (TypeError) still caught; a test pins 20 real error lines that must still match, runlite v0.7.4
