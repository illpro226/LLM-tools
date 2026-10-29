# ISS — structo: wide CSV/TSV and many-attribute XML ignore `--max-tokens`

Status: open
Severity: invariant violation
Opened: 2026-10-29
Fixed: —

## What broke

INVARIANTS: "every rung is bounded … a rung that is still O(input), like one
line per top-level key, means the budget is ignored." The JSON ladder ends in
sibling-key caps, but CSV/TSV column lists and XML attribute lists do not:

```
$ python -c "open('wide.csv','w').write(','.join('c%d'%i for i in range(3000))+'\n'+','.join('1' for i in range(3000))+'\n')"
$ python tools/structo/structo.py wide.csv | wc -c
19962                                   # ~5000 tokens at the default 2000
$ python tools/structo/structo.py wide.csv --max-tokens 50 | wc -c
19962
$ python tools/structo/structo.py wide.csv | head -c 120
structo wide.csv — format: csv (extension)

columns (3000): c0, c1, c2, c3, c4, c5, c6, c7, c8, c9, c10, ...
```

There is no "collapsed for --max-tokens" note either. `wide.tsv` behaves the
same. An element with 3000 attributes
(`<r a0="1" a1="1" … a2999="1"/>`) gives 31985 bytes (~8000 tokens) at the
default and at `--max-tokens 50`. By contrast, 3000 child elements collapse
correctly to `… (3000 nested elements)`.

Expected: the column/attribute list caps like JSON sibling keys
(`c0 … c14 (+2985 more columns)`), with the degradation announced.

## Why

Not verified. The bottom rung for CSV seems to list every header name on one
line, and for XML every attribute name, with no count cap.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: CSV/TSV column and XML attribute lists get capped bottom rungs (100/40/15/5) with a "+N more" note, structo v0.8.1.
