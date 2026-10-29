# ISS — repoindex run from a subdirectory builds a second, nested index and writes a new .gitignore

Status: open
Opened: 2026-10-29
Fixed: —
Severity: bug

## What broke

`--root` defaults to cwd with no repo-root discovery. From a subdirectory
of an indexed repo, `status` says there is no index, and `update` builds a
partial one and adds a `.gitignore` to the user's tree:

```
cd r1 && git init -q && repoindex build          # index at r1/.repoindex
mkdir sub && printf 'def s():\n    pass\n' > sub/s.py && cd sub
repoindex status; echo rc=$?
repoindex: no index -- run `repoindex build`
rc=1
repoindex update
repoindex: built 1 files, 1 symbols -> .repoindex\index.db
repoindex: added .repoindex/ to .gitignore
ls -a
.gitignore  .repoindex/  s.py          # new untracked sub/.gitignore
```

The same happens from `$HOME` or any non-repo directory: it indexes
whatever is below and writes a `.gitignore` there. gitbrief and codediff
stop git discovery at `$HOME` for exactly this reason.

Expected: walk up to the git toplevel (or the nearest existing
`.repoindex/`) when `--root` is not given. Outside any repo, refuse or
require an explicit `--root`.

## Why

`parser.add_argument("--root", default=".")`
(`tools/repoindex/repoindex/cli.py:247`). `build()` always runs
`ensure_gitignore_entry(root)`.

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: without --root, the root is the git toplevel (capped at $HOME), else the nearest .repoindex/, else an error, repoindex v0.1.10
