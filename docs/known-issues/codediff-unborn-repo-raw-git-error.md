# ISS — codediff in a repo with no commits fails with a raw git error

Status: open
Severity: papercut
Opened: 2026-10-29
Fixed: —

## What broke

```
$ git init -q x && cd x && echo 'def a(): pass' > a.py
$ codediff --no-update
codediff: git diff: fatal: ambiguous argument 'HEAD': unknown revision or path not in the working tree.
$ git add a.py && codediff --no-update --staged
codediff: git diff: fatal: ambiguous argument 'HEAD': unknown revision or path not in the working tree.
$ codediff --no-update HEAD
codediff: unknown revision: HEAD
```

The first two are a git error about `HEAD` and a "path not in the working
tree", which reads like a bug in the tool. gitbrief handles the same state
with `no commits yet; nothing to diff against`.

Expected: `codediff: no commits yet; nothing to diff against` (exit 2).
Better still, diff staged/untracked files against the empty tree, which is
what a first commit's review needs.

## Why

`resolve_target` defaults the base to `"HEAD"` without checking that HEAD
exists. The no-target path skips the `rev-parse --verify` that a named
target goes through.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).
