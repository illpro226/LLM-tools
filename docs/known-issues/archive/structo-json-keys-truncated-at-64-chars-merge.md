# ISS — structo: JSON keys are cut at 64 chars, so distinct keys merge

Status: open
Severity: bug
Opened: 2026-10-29
Fixed: —

## What broke

Schema mode caps every string at 64 characters, keys included, and adds no
marker. Two keys that share a 64-character prefix become one key with
over-100% presence and a merged type. The key it prints cannot be used with
`--path`.

```
$ P=$(printf 'p%.0s' $(seq 64)); printf '{"%sA":1,"%sB":"s"}' $P $P > pre.json
$ python tools/structo/structo.py pre.json --max-tokens 0
root: object
  pppp…(64 p's): int|str  200%  e.g. 1, "s"
$ python tools/structo/structo.py pre.json --path "$P" --raw
structo: --path not found in pre.json
$ python tools/structo/structo.py pre.json --path "${P}A" --raw
1
```

Expected: two keys, each 100%. If keys must be shortened for display, add
`…` and keep merging on the full key. Long keys are not exotic: URL- or
path-keyed maps, and hashes used as keys.

## Why

`json_events(full=False)` applies the 64-char string cap (meant for example
values) to key tokens too, and `Shape` merges on the truncated text.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: validating streaming JSON tokenizer (decoded escapes, uncapped keys, NaN/Infinity as floats, one-line exit-2 errors with line/col), structo v0.8.0.
