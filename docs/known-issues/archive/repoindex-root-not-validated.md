# ISS — `repoindex --root` creates a missing directory, and a file root gives a traceback

Status: open
Opened: 2026-10-29
Fixed: —
Severity: bug

## What broke

A mistyped `--root` makes a new directory tree and reports success:

```
repoindex --root /tmp/aud/nope build; echo rc=$?
repoindex: built 0 files, 0 symbols -> .repoindex\index.db
repoindex: added .repoindex/ to .gitignore
rc=0
ls -a /tmp/aud/nope
.gitignore  .repoindex/
```

A file as root gives a traceback:

```
repoindex --root c2/f.txt build; echo rc=$?
FileNotFoundError: [WinError 3] The system cannot find the path specified: '...\c2\f.txt\.repoindex'
rc=1
```

Expected: `repoindex: --root X: not a directory`, exit 2, and nothing
created.

## Why

`build()` calls `os.makedirs(os.path.join(root, ".repoindex"),
exist_ok=True)` (`tools/repoindex/repoindex/cli.py:58`), which creates
every missing parent, and nothing checks `--root` first.

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: --root must be an existing directory, else a one-line error with exit 2 and nothing created, repoindex v0.1.10
