# ISS — sgrep rejects grep's `-e PATTERN`, the usual way to search for a leading dash

Status: open
Opened: 2026-10-29
Fixed: —
Severity: papercut

## What broke

```
$ sgrep -e alpha src; echo "exit $?"
usage: sgrep [-h] [-i] [-F] [-w] ...
sgrep: error: unrecognized arguments: -e
exit 2

$ sgrep -foo .
sgrep: error: unrecognized arguments: -foo
```

`sgrep -- -foo .` works, but neither error message says so. `-n` is
already accepted and ignored "because rejecting it cost a round-trip"
(`tools/sgrep/sgrep.py:448`). `-e` is the same kind of grep/rg reflex,
and it is the flag reached for when the pattern starts with `-`.

Expected: `-e/--regexp PATTERN` sets the pattern (all PATH arguments are
then positional), or at least the usage error suggests `sgrep -- -foo`.

## Why

The pattern is a required positional argument, and argparse treats any
leading `-` token as an option.

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: `-e/--regexp PATTERN` (repeatable) sets the pattern, `-e -foo` works, and the unrecognized-argument error names `-e PATTERN or -- PATTERN`; sgrep v0.8.1
