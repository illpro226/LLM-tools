# ISS — runlite usage errors exit 2, colliding with the passthrough code

Status: open
Opened: 2026-10-29
Fixed: —
Severity: bug (contradicts the documented exit-code contract)

## What broke

The docs say 125 and 127 are reserved for runlite's own failures and that
every other code is the wrapped command's (`docs/reference/REF-tool-gotchas.md`,
`tools/runlite/STATUS.md`). `runlite trace` documents 0/1/125. A flag
error exits 2, which a caller cannot tell apart from a command that exited 2.

```
runlite --max-tokens abc -- python -c "pass"; echo rc=$?
usage: runlite [options] -- CMD [ARGS...]
runlite: error: argument --max-tokens: invalid int value: 'abc'
rc=2

runlite --bogus -- python -c "pass"; echo rc=$?     # rc=2
runlite trace --bogus; echo rc=$?                   # rc=2
```

Meanwhile `runlite` with no command exits 125.

Expected: usage errors exit 125 (runlite's own failure), as the
missing-command case already does. If 2 is kept, the docs should say so.

## Why

argparse's `parser.error()` calls `sys.exit(2)`. Neither parser in
`tools/runlite/runlite.py` overrides `error()` or catches `SystemExit`.

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: both argparse parsers override error() to exit 125 (EXIT_INTERNAL) with the usual usage/error text, runlite v0.7.5
