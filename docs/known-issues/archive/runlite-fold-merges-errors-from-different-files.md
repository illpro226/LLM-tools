# ISS — repeat folding merges errors from different files when the paths differ by a digit

Status: open
Opened: 2026-10-29
Fixed: —
Severity: bug

## What broke

Folding treats a problem's whole text, path included, as the shape. Two
files whose names differ only in a number fold into one line, and the
second file disappears from the report. Files whose names differ in letters
do not fold.

```
runlite -- python -c "
print('api/v1/views.py:10: error: name \"y\" is not defined')
print('api/v2/views.py:10: error: name \"y\" is not defined')
print('api/a.py:10: error: name \"y\" is not defined')
print('api/b.py:10: error: name \"y\" is not defined')
raise SystemExit(1)"

# runlite: exit 1 in 0.06s (generic) 4 problems (3 distinct)
api/v1/views.py:10: error: name "y" is not defined  (×2 similar)
api/a.py:10: error: name "y" is not defined
api/b.py:10: error: name "y" is not defined
```

`api/v2/views.py` is not named anywhere. At scale,
`src/mod{0..499}.py:N: error: …` folds 500 files into one line:
`src/mod0.py:0: … (×200000 similar)`.

Expected: problems in different files never fold, or the folded line lists
how many distinct files it covers. Then `v1`/`v2`, `test_1.py`/`test_2.py`
and `0001_x.py`/`0002_x.py` stay visible.

## Why

`_shape()` (`tools/runlite/runlite.py:62`) replaces every `\d+` in the
title, digits inside the path included. Folding then keys on that shape.

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: the fold key keeps unquoted file paths verbatim (only the line number and other values vary), so problems in different files never fold; 500 files give 500 distinct lines bounded by the budget ladder, runlite v0.7.3
