# ISS — repomap writes CRLF on Windows, so its output overshoots --max-tokens

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: invariant violation (budget), papercut (line endings)

## What broke

Fixture: 3,000 one-function Python files (the same tree as
`repomap-negative-max-tokens-means-unbounded.md`).

```
$ repomap big > big.txt
$ wc -lc big.txt
  428 12379 big.txt          # 12379 / 4 = 3094 tokens > 3000 default cap
$ tr -d '\r' < big.txt | wc -c
11951                        # 2987 tokens: the budget was met before CRLF
```

Every line ends `\r\n`. The ladder counts one byte per newline, so on
Windows the cap is exceeded by one byte per line, about 3.5% here. Like the
archived `sgrep-files-only-emits-crlf-paths-on-windows.md`, a `$(repomap …)`
capture or a pipe into another tool keeps a stray `\r` on every line.

Expected: `\n` line endings on every platform, as sgrep has done since that fix.

## Why

`main` reconfigures stdout with `encoding="utf-8", errors="replace"` but not
`newline="\n"` (`tools/repomap/repomap.py:852`). sgrep sets it
(`tools/sgrep/sgrep.py:527`).

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: stdout reconfigured with `newline="\n"`, pinned by test_stdout_uses_lf_line_endings, repomap v0.5.1.
