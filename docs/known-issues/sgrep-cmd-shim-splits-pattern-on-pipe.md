# sgrep through the `.cmd` shim runs `|` in a pattern as a cmd.exe pipe

Status: open
Opened: 2026-10-09

## What broke

From PowerShell, a regex alternation never reaches sgrep:

```
PS> sgrep "prefix_breakdown|token_audit" STATUS.md --counts-only
'token_audit' is not recognized as an internal or external command,
operable program or batch file.
(exit 255)
```

The same call from Git Bash, which goes through the extensionless `sh` shim,
works. Alternation is the most common sgrep pattern, so every PowerShell user
of the shim hits this. Any tool given a `|`, `&`, `<` or `>` in an argument
breaks the same way.

## Why

`bin/sgrep.cmd` is `@python "%~dp0..\tools\sgrep\sgrep.py" %*`. PowerShell
strips the quotes from an argument that has no spaces when it calls a native
command, so cmd.exe receives `prefix_breakdown|token_audit` bare. When it
expands `%*`, it reads the `|` as a pipe.

## What changed

Nothing yet. Candidates: add a `.ps1` shim next to each `.cmd` (PowerShell
prefers it, and it passes arguments without going through cmd.exe), or
document `--%` / single quotes plus escaping. Found while auditing the prompt
prefix (`docs/reference/REF-token-cost-map.md`). Since then, Claude Code's
PowerShell tool is off in this setup, so agents here no longer hit it; people
using PowerShell still do.
