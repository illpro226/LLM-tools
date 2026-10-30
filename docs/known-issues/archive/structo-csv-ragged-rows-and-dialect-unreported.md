# ISS — structo CSV: ragged rows drop values silently; `;`-delimited files read as one column

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

```
$ printf 'a,b\n1,2\n3\n4,5,6\n' > rag.csv
$ python tools/structo/structo.py rag.csv
columns (2), rows 3:
  a  int    null 0%  min 1 max 4  distinct 3
  b  int    null 33%  min 2 max 5  distinct 2
sample rows (3):
  ...
```

The extra `6` is not counted anywhere and nothing says rows have varying field
counts, which is the first thing to know about a broken export.

```
$ printf 'a;b\n1;2\n' > semi.csv
$ python tools/structo/structo.py semi.csv
columns (1), rows 1:
  a;b  str    null 0%  min "1;2" max "1;2"  distinct 1
```

Expected: a `ragged: N rows with ≠2 fields` line. Semicolon-delimited CSV
(Excel's export in most European locales) gets detected with `csv.Sniffer`
on the first line, or at least a hint when the single header contains `;`.

## Why

Rows are zipped to the header, and the delimiter is fixed by extension.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: a `ragged: N rows with ≠K fields` line, and a `.csv` header with `;` and no `,` is read `;`-delimited (header names the delimiter), structo v0.9.0
