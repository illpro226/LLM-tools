# ISS — `repoindex build` deletes the index first; readers see an empty index and concurrent builds crash

Status: open
Opened: 2026-10-29
Fixed: —
Severity: bug

## What broke

`build` removes `.repoindex/index.db`, recreates the schema, and fills it
in one transaction. In that window:

1. A query gets an empty index and exits 0. That reads as "no callers",
   "no tests", and so on:

```
# 88-file repo (copy of tools/ + archive/)
repoindex build > b.log 2>&1 &  for i in $(seq 1 12); do repoindex sql "select count(*) from files" | tail -1; done
0
0
0
88
88
...
```

2. Two builds at once (an agent and a hook, two sessions, codediff
   implicitly updating) crash with a traceback on Windows:

```
for i in 1 2 3; do (repoindex build; echo rc=$?) & done; wait
repoindex: built 88 files, 1601 symbols -> .repoindex\index.db
rc=0
PermissionError: [WinError 32] The process cannot access the file because it is being used by another process: '...\.repoindex\index.db'
rc=1
PermissionError: [WinError 32] ...
rc=1
```

Expected: build into a temp file in `.repoindex/` and `os.replace()` it
over the old one, so readers see either the old index or the new one.
Concurrent builds should serialise or fail with a one-line message.

## Why

`build()` (`tools/repoindex/repoindex/cli.py:56-62`) does
`os.remove(db_path)`, then `connect` and `init_schema` on the same path
before any data is written.

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: build writes a temp file and os.replace()s it over the index, repoindex v0.1.9
