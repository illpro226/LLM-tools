# ISS — xread: one unparseable file aborts a multi-file call, and the error names no file

Status: open
Severity: bug
Opened: 2026-10-29
Fixed: —

## What broke

`xread a.py b.py --symbol f` fails outright when any one file does not parse,
even if the symbol is in the other file. The error does not say which file
failed, and with `errors="replace"` decoding a latin-1 file reports a U+FFFD
the file does not contain.

```
$ printf 'def f():\n    pass\n' > a.py
$ printf 'caf\xe9 = 1\ndef h():\n    pass\n' > latin1.py
$ python tools/xread/xread.py a.py latin1.py --symbol f
xread: python parse error: invalid character '�' (U+FFFD) (<unknown>, line 1)
[exit 2]
```

Expected: `a.py:1-2` printed, and a per-file note such as
`latin1.py: python parse error (line 1): not valid UTF-8`, naming the file.
`--headings` on several files fails the same way.

## Why

`load()` parses every file up front and `parse_python` raises `XreadError`
on `SyntaxError` without the path; the exception ends the whole call.
`ast.parse` is called without a filename, hence `<unknown>`.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: load() records a per-file parse error (path, line, "not valid UTF-8") and the other files still answer; results print, errors on stderr (inline for --headings), exit 2, xread v0.8.0
