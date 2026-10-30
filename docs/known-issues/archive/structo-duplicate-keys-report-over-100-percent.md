# ISS — structo: a duplicate JSON key reports presence over 100%

Status: resolved
Severity: papercut
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

```
$ printf '{"a":1,"a":"x"}' > dupk.json
$ python tools/structo/structo.py dupk.json
root: object
  a: int|str  200%  e.g. 1, "x"
```

Presence is documented as "key presence / parent object instances", so it
should never pass 100%. Expected: `a: str 100%` (last wins, as with
`json.load`), or `100%` with a `duplicate key` note. Duplicate keys do
turn up in hand-edited config and in some log emitters.

## Why

Presence is counted per key event, not per distinct key per object.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: a key repeated within one object counts once (first value described) and the header counts the repeats, structo v0.9.0
