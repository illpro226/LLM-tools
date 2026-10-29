# ISS — gitbrief show accepts a range as a commit and fails with a mangled git error

Status: resolved
Severity: bug
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

```
$ gitbrief show HEAD~1..HEAD
gitbrief: git log: fatal: ambiguous argument 'aa4eca137baeb68c5464e88838f2b2a1e5f7c2e7
$ echo $?
2
```

The message is cut off mid-quote and never says what was wrong. Same for
`HEAD..HEAD~1`, `A...B` and `HEAD^@`. Expected: the existing
"`X: no such file in the repo or working tree, and not a commit`" error,
or better, "show takes one commit, not a range".

## Why

`view_show` resolves a non-file name with
`_git("rev-parse", "--verify", "-q", path + "^{commit}", ok_codes=(0, 1))`
and treats any non-empty stdout as success. For a range, `rev-parse`
exits **1** but still prints both ends (`<sha>\n^<sha>`), so the
two-line string is passed on to `view_commit` as one revision, and
`git log -1 "<sha>\n^<sha>"` fails. The error shown is the first line of
that failure. The return code is ignored; only stdout is checked.

```
$ git rev-parse --verify -q "HEAD..HEAD~1^{commit}"; echo "rc $?"
16b4e26c795c8947cdca3c82658367f1958f4d15
^aa4eca137baeb68c5464e88838f2b2a1e5f7c2e7
rc 1
```

`view_pr` uses the same `--verify ... ok_codes=(0, 1)` + `.strip()` test
for its base; `pr main..feature` is stopped later by `merge-base` with a
raw git error. codediff has the same pattern
(`codediff-multi-rev-spec-accepted-as-revision.md`).

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: `_resolve_commit` rejects range specs in `show` and `pr` with "X is a range; … not a range" (exit 2); gitbrief v0.4.4
