# runlite cannot run a .sh script on Windows

**RESOLVED 2026-10-21 (runlite v0.7.1)** `.sh`/shebang scripts run through Git Bash.

Status: fixed
Fixed: 2026-10-21
Opened: 2026-10-10

## What broke

Wrapping a project's shell script, from Git Bash on Windows, fails before
the script starts:

```
$ runlite -- ./scripts/deploy.sh
runlite: [WinError 193] %1 is not a valid Win32 application
```

Seen in bible-atlas (`scripts/deploy.sh`, a `#!/usr/bin/env bash` script with
the executable bit set). Running it as `"C:/Program Files/Git/bin/bash.exe"
./scripts/deploy.sh` worked, which meant losing runlite's log capture and
summary for a 60-second build log.

## Why

Most likely runlite hands argv straight to `subprocess` with no shell.
Windows' `CreateProcess` cannot execute a shebang script, so it raises
WinError 193. This was not confirmed in the runlite source. It is the same
class as the archived `runlite-npx-not-found-windows.md` (a `.cmd` shim not
resolved), but for a different file type.

## Expected

When argv[0] is a file whose first line is a `#!` shebang (or ends in `.sh`),
run it through Git Bash's `bash.exe` on Windows. Do not use bare `bash`,
which resolves to WSL on this workstation.

## What changed

runlite v0.7.1: `_shell_script_runner` sends a `.sh` or `#!` sh/bash argv[0] through
Git Bash's `bash.exe`, located by walking up from `git` on PATH (never bare `bash`).
Verified: `runlite -- ./rl_demo.sh` reports exit 3 with the log tail.
