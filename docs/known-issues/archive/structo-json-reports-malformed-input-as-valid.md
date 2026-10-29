# ISS — structo reports malformed JSON as a valid schema, exit 0

Status: open
Severity: bug
Opened: 2026-10-29
Fixed: —

## What broke

The streaming tokenizer validates nothing, so broken files come back as
confident, plausible schemas:

```
$ printf '{"a":1' > trunc.json          # truncated download
$ python tools/structo/structo.py trunc.json
root: object
  a: int  100%  e.g. 1                  [exit 0]

$ printf 'garbage' > g.json
root: empty                             [exit 0]
$ printf '' > e.json                    # with a .json extension
root: empty                             [exit 0]
$ printf '{"a" 1}'                      -> a: int 100%            [exit 0]
$ printf '{a:1}'                        -> "": int 100%           [exit 0]
$ printf '[1 2]'                        -> array len 2            [exit 0]
$ printf '{"a":tru}'                    -> a: int  e.g. tru       [exit 0]
$ printf '{"a":1e}'                     -> a: float  e.g. 1e      [exit 0]
$ printf '[1,2,]'                       -> array len 2            [exit 0]
$ printf '{"a":1}{"b":2}'               -> root: object ×2        [exit 0]
```

Expected: invalid JSON gives `structo: FILE: invalid JSON at line L, col C`
with exit 2. "Is this file even valid?" is often the reason for running structo
on it, and a truncated file that reads as fine is the worst answer. The empty
`.json` case is inconsistent with `.csv` (`structo: empty file`, exit 2) and with
the sniffed-empty rule in STATUS.

## Why

`json_events` drops `,` and `:` as "structure we do not need", accepts any run
of `[-0-9a-z.+]` as a number or literal and classifies it by character, ignores
unexpected characters, and never checks at EOF that the stack is empty.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit. Related, filed
separately: `structo-json-tracebacks-on-unbalanced-brackets.md`,
`structo-json-nan-infinity-corrupt-the-schema.md`.

Resolved: validating streaming JSON tokenizer (decoded escapes, uncapped keys, NaN/Infinity as floats, one-line exit-2 errors with line/col), structo v0.8.0.
