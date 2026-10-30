# ISS — structo accepts nonsensical flag values silently

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

```
$ printf '{"a":{"d":[{"e":1},{"e":2}]}}' > p.json
$ python tools/structo/structo.py p.json --sample 0      # becomes 1: "(first 1 sampled ~)"
$ python tools/structo/structo.py p.json --sample -5     # also becomes 1
$ python tools/structo/structo.py p.json --max-tokens -1 # silently unbounded
$ python tools/structo/structo.py p.json --select ''     # ignored, prints the schema
$ printf 'a,b\n1,2\n' > t.csv
$ python tools/structo/structo.py t.csv --select a,zz    # typo'd column: an empty cell per row, exit 0
a	zz
1	
```

Expected: `--sample` below 1, negative `--max-tokens` and empty `--select` are
usage errors. A `--select` field matching no CSV header is an error, or at least a
stderr warning: a CSV's columns are known up front, unlike JSONL's optional
fields. Note that xread treats `--max-tokens -1` differently: it runs
the ladder (`xread-flag-validation-gaps.md`).

## Why

`max(1, args.sample)` clamps instead of rejecting. A negative budget falls into
the "0/falsy means unbounded" branch, and `''` is falsy.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: `--sample` < 1, negative `--max-tokens` and empty `--select` are argparse usage errors (exit 2, same messages as xread); a CSV `--select` column not in the header exits 2 listing the columns, structo v0.9.0
