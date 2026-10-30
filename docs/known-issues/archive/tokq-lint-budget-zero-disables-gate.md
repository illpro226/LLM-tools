# ISS — `tokq lint --budget 0` silently disables the gate

Status: open
Opened: 2026-10-29
Fixed: —
Severity: papercut / doc drift

## What broke

The help text reads "exit nonzero if any PATH exceeds N tokens". With
`N = 0`, a 2.7M-token directory passes:

```
tokq lint . --budget 100; echo rc=$?
...
BUDGET EXCEEDED: . is 2709627 tokens > budget 100
rc=1

tokq lint . --budget 0; echo rc=$?
...
3 findings; total 2709627 tokens
rc=0
```

Expected: either `0` means "nothing may exceed 0" (any non-empty path
fails), or the help says `0 = off`. Every other `0` in this suite is
documented (`--max-tokens 0 = unbounded`). A script that computes its
budget and gets 0 passes silently.

## Why

`--budget` defaults to 0, and the check is `if args.budget and …`
(`tools/tokq/tokq.py:384`), so 0 doubles as "unset".

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: the gate is off only when `--budget` is absent; `--budget 0` fails any non-empty PATH (help + ADR-004 contract), and negative values exit 2; tokq v0.2.1
