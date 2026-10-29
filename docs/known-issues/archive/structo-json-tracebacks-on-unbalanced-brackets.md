# ISS — structo tracebacks on JSON with unbalanced brackets

Status: open
Severity: bug
Opened: 2026-10-29
Fixed: —

## What broke

Two tracebacks, both with exit 1 rather than the documented one-line error and exit 2:

```
$ printf '{"a":1}}' > m6.json
$ python tools/structo/structo.py m6.json
  ...
  File "...structo.py", line 452, in feed
    self.cstack.pop()
IndexError: pop from empty list

$ printf '{"a":[1,2}' > m8.json
$ python tools/structo/structo.py m8.json
  ...
  File "...structo.py", line 485, in emit
    parts.append("len %d" % hi if lo == hi else "len %d..%d"
TypeError: %d format: a real number is required, not NoneType
```

Expected: `structo: m6.json: invalid JSON at line 1, col 8 (unexpected '}')`, exit 2.
STATUS says malformed input gets one-line errors, not tracebacks. That holds for
YAML/CSV/TOML but not JSON.

## Why

`json_events` emits whatever closers it sees with no check that they match the
open stack, and `Shape.feed` pops blindly. A `}` that closes a `[` leaves the
array's length stats unset (`None`), and the renderer then formats them.

## What changed

Nothing yet. Found in the 2026-10-29 xread/structo audit.

Resolved: validating streaming JSON tokenizer (decoded escapes, uncapped keys, NaN/Infinity as floats, one-line exit-2 errors with line/col), structo v0.8.0.
