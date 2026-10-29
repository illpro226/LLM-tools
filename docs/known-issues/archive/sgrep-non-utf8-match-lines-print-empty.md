# ISS — sgrep prints non-UTF-8 match lines as empty text

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: bug

## What broke

A match in a latin-1 (or any non-UTF-8) file prints as a `path:line:` row
with no text. The match is real and counted, but the line that matched is gone.

```
$ printf 'caf\xe9 alpha\n' > latin1.txt
$ sgrep alpha latin1.txt
== latin1.txt (1 match) ==
latin1.txt:1: 
$ echo $?
0
```

Expected: the line text, with the undecodable byte replaced
(`caf� alpha`), the same way `errors="replace"` handles it elsewhere in
the suite.

## Why

`rg --json` emits `"lines": {"bytes": "<base64>"}` instead of
`{"text": ...}` when a line is not valid UTF-8. `parse_stream` reads only
`data["lines"].get("text") or ""` (`tools/sgrep/sgrep.py:153`), so every
such line becomes `""`. Context lines go through the same path. (Paths
take the same branch at `:143`, but there the match is skipped outright.
See the note in the audit report: on Windows, NTFS paths are always
UTF-16, so that case could not be reproduced here.)

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: parse_stream decodes rg's base64 `bytes` lines and paths as UTF-8 with replacement, sgrep v0.7.2
