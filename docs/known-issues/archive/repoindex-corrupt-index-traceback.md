# ISS — a corrupt, empty or truncated index.db makes `status`/`update` traceback

Status: open
Opened: 2026-10-29
Fixed: —
Severity: bug

## What broke

```
printf 'def f():\n    pass\n' > a.py && repoindex build
echo "not a database" > .repoindex/index.db
repoindex status; echo rc=$?
  File ".../repoindex/cli.py", line 154, in status
    conn.execute("SELECT path, language, mtime FROM files")}
sqlite3.DatabaseError: file is not a database
rc=1
repoindex update        # same: sqlite3.DatabaseError from conn.executescript(SCHEMA)
```

Other states fail the same way:

- A 4 KB truncated copy of a real db gives `database disk image is
  malformed` (a traceback) on both commands.
- A zero-byte `index.db` makes `status` traceback with `no such table:
  files`.
- `.repoindex/index.db` as a directory makes `status` traceback, and
  `build` traceback with `PermissionError` from `os.remove`.

`sql` handles it: `repoindex sql: file is not a database`, rc=2. `build`
also recovers from a garbage file. So the fix is only to route
status/update through the same handling.

Expected: a one-line error that names the file and says to run
`repoindex build`. Better still, `update` falls back to `build`, as it
already does when the file is missing.

## Why

`status()` and `update()` (`tools/repoindex/repoindex/cli.py:88-183`) do
not catch `sqlite3.DatabaseError`.

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: status/sql give a one-line "run repoindex build" error and update rebuilds, repoindex v0.1.9
