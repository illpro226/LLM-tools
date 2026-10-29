# ISS — structo schema output mangles JSON escapes in keys and examples

Status: open
Severity: bug
Opened: 2026-10-29
Fixed: —

## What broke

Fixture (write it with an editor or Write tool: a bash heredoc collapses `\\`):

```
{"q\"x":1,"t":"caf\u00e9","path":"C:\\Users\\me","nl":"a\nb"}
```

```
$ python tools/structo/structo.py esc3.json
root: object
  q"x: int  100%  e.g. 1
  t: str  100%  e.g. "cafu00e9"
  path: str  100%  e.g. "C:\Users\me"
  nl: str  100%  e.g. "anb"
$ python tools/structo/structo.py esc3.json --path t --raw
café
```

Expected: `"café"` and `"a\nb"` (escaped, so the line stays one line). A key
containing `\n` or `\uXXXX` is printed in a form `--path` will not match
(`{"a\nb":1}` shows `anb`, and `--path anb` gives `not found`).

## Why

`json_events(full=False)` "keeps escapes undecoded" by appending only the
character after the backslash, which drops the escape. `--raw` uses
`full=True` and is correct.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: validating streaming JSON tokenizer (decoded escapes, uncapped keys, NaN/Infinity as floats, one-line exit-2 errors with line/col), structo v0.8.0.
