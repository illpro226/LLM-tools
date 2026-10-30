# ISS — gitbrief/codediff: a ceiling refusal reads as "not a git repository", and `=0` turns the ceiling off

Status: resolved
Severity: papercut (both tools)
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

Inside a repo whose root is exactly `$HOME` (`USERPROFILE` on Windows),
which is the one case ADR-007/ADR-008 exclude on purpose:

```
$ cd ~/sub && git status --short | head -1
?? "../untr ack.py"                     # git: fine
$ gitbrief log -n 1
gitbrief: git rev-parse: fatal: not a git repository (or any of the parent directories): .git
$ codediff
codediff: git rev-parse: fatal: not a git repository (or any of the parent directories): .git
```

(Reproduced by pointing `USERPROFILE` at a throwaway repo and running
from a subdirectory.)

1. **No hint.** The error is git's own message, and it is false from the
   user's point of view: git itself sees the repo. Nothing mentions the
   `$HOME` ceiling or `GITBRIEF_NO_CEILING` / `CODEDIFF_NO_CEILING`, so the
   only way to find the cause is to read the source docstring. Expected:
   when discovery fails and `GIT_CEILING_DIRECTORIES` was set by the tool,
   append `(git discovery stops at $HOME; set GITBRIEF_NO_CEILING=1 if this
   repo is the one you mean)`.
2. **`=0` means on.** `GITBRIEF_NO_CEILING=0` and `CODEDIFF_NO_CEILING=0`
   both *disable* the ceiling. The docs say `=1`, and `0` reads as
   "don't lift it":

```
$ GITBRIEF_NO_CEILING=0 gitbrief log -n 1
aa4eca1 merge feature (t)
$ GITBRIEF_NO_CEILING= gitbrief log -n 1
gitbrief: git rev-parse: fatal: not a git repository …
```

## Why

`_git_env()` in both tools tests `env.get("…_NO_CEILING")` for
truthiness. Any non-empty string, including `"0"` and `"false"`, lifts
the ceiling. The discovery failure is passed through as the first line of
git's stderr, with no knowledge that the tool set the ceiling.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: `0`/`false`/`no`/`off`/empty no longer lift the ceiling, and when the `$HOME` ceiling hides a repo at `$HOME` the error appends `(git discovery stops at $HOME; set …_NO_CEILING=1 if the repo at … is the one you mean)`, gitbrief v0.5.0 and codediff v0.7.0.
