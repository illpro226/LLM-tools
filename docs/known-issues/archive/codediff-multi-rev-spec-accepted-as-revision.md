# ISS — codediff accepts multi-revision specs like `HEAD^@` and produces a wrong diff

Status: resolved
Severity: bug
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

In a repo whose HEAD is a merge commit:

```
$ codediff --no-update "HEAD^@"
codediff: working tree vs HEAD^@ (6 files)

API changes
  + g() (func)  untr ack.py:1

5 of 6 files, 80% of changed lines not analyzed: blob.bin, crlf.txt, main.txt, sp ace2.txt, ünï.txt
…
$ echo $?
0
```

`HEAD^@` means "all parents of HEAD", which is two revisions. The output
claims to be the working tree against one revision. It is actually
whatever `git diff <p1> <p2>` plus untracked files gives, and a staged
new file (`my mod ü.py`) is missing. It exits 0. `HEAD^!` and other specs
that expand to more than one revision have the same problem.

Expected: `codediff: unknown revision: HEAD^@`, or "expected one
revision or A..B", with exit 2.

## Why

`resolve_target` checks a plain target with
`_git("rev-parse", "--verify", "-q", target, ok_codes=(0, 1)).strip()`
and only tests stdout for being non-empty. For a multi-revision spec,
`rev-parse --verify` exits 1 but still prints every expanded revision, so
the check passes. Same root cause as
`gitbrief-show-range-treated-as-commit.md`.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: each side of a target must resolve to exactly one revision (`rev-parse --verify` exit 0 and one line), else exit 2 with `unknown revision: … (expected one revision or A..B)`; regression test `test_multi_revision_spec_is_rejected`, codediff v0.6.5.
