# ISS — structo prints newlines inside CSV header names raw, breaking its layout

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

A quoted CSV header containing a newline (legal RFC 4180, common in Excel
exports with wrapped header cells) is printed verbatim, so one column
spans two output lines and the column alignment breaks:

```
$ python -c "open('nlh.csv','w').write('\"a\nb\",c\n1,2\n')"
$ python tools/structo/structo.py nlh.csv
columns (2), rows 1:
  a
b  int    null 0%  min 1 max 1  distinct 1
  c     int    null 0%  min 2 max 2  distinct 1
```

An unterminated quote in the header (`a,"b\n1,2\n`) does the same: the rest
of the file becomes one header name spread over several lines, with `rows 0`
and no warning. Expected: names escaped (`"a\nb"`) so each line stays one
line, and a note on an unterminated quote.

## Why

Column names go into the output unescaped. The `--select` path already turns
tabs and newlines into spaces, but the schema path does not.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: header names, sample cells and min/max previews with control characters print JSON-escaped; an unterminated header quote is noted, structo v0.9.0
