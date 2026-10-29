# ISS — sgrep tracebacks with exit 1 ("no matches") when --rg / SGREP_RG is not an executable

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: bug

## What broke

A missing binary gets the clean error message. A path that exists but cannot
be executed (a directory, or a non-executable file) produces a Python
traceback, and the exit code is **1**, which sgrep documents as "no matches".

```
$ sgrep alpha src --rg "$PWD/src"; echo "exit $?"
Traceback (most recent call last):
  ...
PermissionError: [WinError 5] Access is denied
exit 1

$ SGREP_RG="$PWD/src/a.py" sgrep alpha src
  ...
OSError: [WinError 193] %1 is not a valid Win32 application
```

A caller that branches on the exit code reads either case as "the
pattern is absent". On POSIX the same paths raise `PermissionError`.

Expected: `sgrep: cannot run ripgrep (%r): <reason>` and exit 2, like the
`FileNotFoundError` branch.

## Why

`run_rg` catches only `FileNotFoundError` around `subprocess.Popen`
(`tools/sgrep/sgrep.py:176`). `PermissionError` and the generic `OSError`
escape `main`'s `except SgrepError`. An uncaught exception exits with 1.

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: run_rg catches OSError around Popen and reports `cannot run ripgrep (...): <reason>` with exit 2, sgrep v0.7.1
