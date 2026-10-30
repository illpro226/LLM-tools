# ISS — gitbrief hunks says "no changes" for a path that does not exist

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

```
$ gitbrief hunks nope.txt
no changes in nope.txt
$ echo $?
0
```

`gitbrief show nope.txt` was fixed for exactly this case
(`archive/gitbrief-show-says-no-changes-for-a-nonexistent-path.md`) and
now exits 2 with `nope.txt: no such file in the repo or working tree, and
not a commit`. `hunks` with a typo'd or wrong-directory path still states
a definite, wrong fact. A mistyped path reads as "that file is clean".

Expected: the same existence check as `show`. A path that is neither on
disk nor in `ls-files` is an error. An untracked file gets the "is
untracked" message.

## Why

`view_hunks` returns `"no changes in " + ", ".join(paths)` whenever the
parsed diff is empty. It does not run the `os.path.exists` / `ls-files`
check that `view_show` added.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: an empty `hunks PATH` result now runs the same existence check as `show`: exit 2 with `nope.txt: no such file in the repo or working tree`, or `is untracked`, gitbrief v0.5.0.
