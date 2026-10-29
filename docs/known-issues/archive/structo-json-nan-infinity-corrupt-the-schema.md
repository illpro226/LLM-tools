# ISS — structo: one `NaN`/`Infinity` value corrupts every later key in the schema

Status: open
Severity: bug
Opened: 2026-10-29
Fixed: —

## What broke

Python's `json.dumps` writes `NaN`, `Infinity` and `-Infinity` by default, so
real data files (pandas/numpy dumps, metrics) contain them. One such value
shifts the key/value pairing for the rest of the object:

```
$ printf '{"a":NaN,"b":1,"c":Infinity}' > nan2.json
$ python tools/structo/structo.py nan2.json
root: object
  a: int|str  200%  e.g. "b", 1
  c: int  300%  e.g. nf, n
[exit 0]
```

`printf '{"a":NaN}'` prints `root: object` with no keys at all. Expected:
`a: float`, `b: int`, `c: float`, each 100% (or a clear refusal, as
`json.load(..., parse_constant=...)` users would expect).

## Why

In `json_events`, `N` and `I` are not atom-start characters, so `NaN` is
skipped character by character: `a` and `n` are in the atom alphabet and become
stray scalars. The key `"b"` is then taken as `a`'s value, and pairing stays
off by one from there on.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: validating streaming JSON tokenizer (decoded escapes, uncapped keys, NaN/Infinity as floats, one-line exit-2 errors with line/col), structo v0.8.0.
