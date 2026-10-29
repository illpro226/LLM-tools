# ISS — a Python file that fails to parse is indexed with zero symbols, silently

Status: open
Opened: 2026-10-29
Fixed: —
Severity: invariant violation (INVARIANTS.md § Semantics: "Uncertainty is
stored, not hidden")

## What broke

```
printf 'def ok(:\n  pass\n' > broken.py
python -c "open('deep.py','w').write('x = ' + '('*5000 + '1' + ')'*5000 + '\n')"
printf 'def f():\n    return 1\n' > ok.py
repoindex build
repoindex: built 3 files, 1 symbols -> .repoindex\index.db
repoindex sql "select path from files"      # broken.py, deep.py, ok.py
repoindex sql "select qualname from symbols" # ok.py::f only
repoindex status
repoindex status: fresh
```

Neither `build`, `status` nor any table says that two files could not be
parsed. A file with a syntax error mid-edit is the common case. Its
symbols, refs and test links vanish, and codediff and any `sql` consumer
read that as "no symbols here". The code comment at
`tools/repoindex/repoindex/cli.py:35` already calls this exact outcome
("indexed with no symbols, silently") the harm the BOM fix avoided.

Expected: record a parse failure (a `files.parse_error` column, or a
`meta`/warnings row), and have `build`/`update`/`status` report a count:
`2 file(s) could not be parsed`.

## Why

`extract.py:319` catches `SyntaxError` and returns an empty
`ExtractedFile`. The 5000-deep nesting case is swallowed too (no
`deep.py::x`, though `x = …` at module level is a const symbol elsewhere).

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: parse failures go to a new parse_errors table and build/update/status report the count, repoindex v0.1.11
