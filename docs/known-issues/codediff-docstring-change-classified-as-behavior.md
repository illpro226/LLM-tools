# ISS — codediff lists a docstring-only edit under "Behavior changes"

Status: open
Severity: papercut
Opened: 2026-10-29
Fixed: —

## What broke

Change only the docstring of `alpha` (`"""Doc."""` → `"""Better doc."""`):

```
$ codediff --no-update HEAD~1..HEAD
codediff: HEAD vs HEAD~1 (1 file)

Behavior changes
  ~ alpha()  "Doc." → "Better doc."  lib.py:4
```

The detail is right, but the category is not. A docstring change does
not change behaviour, and a reviewer scanning for "Behavior changes" gets
a false positive. A comment-only change in the same function is correctly
reported as `Mechanical  formatting/comment-only`. A markdown edit goes
under `Doc changes`.

Expected: `Mechanical` (or `Doc changes`) `~ alpha()  docstring changed`.

## Why

Not verified in the source. The docstring difference is detected and
described, but it is filed in the behavior bucket.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).
