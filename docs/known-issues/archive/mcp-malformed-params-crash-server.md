# ISS — mcp: malformed params, an unhashable tool name or a NUL byte kill the server

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: bug (mcp v0.1.1)

## What broke

Four inputs raise an uncaught exception in `handle()`/`run_tool()`. The
server prints a traceback to stderr and exits 1. Every later request on the
connection is lost, and the client has to restart it.

| input line | exception |
|---|---|
| `{"jsonrpc":"2.0","id":1,"method":"initialize","params":"x"}` | `AttributeError: 'str' object has no attribute 'get'` (`_initialize`, server.py:164) |
| `{"jsonrpc":"2.0","id":1,"method":"tools/call","params":[1]}` | `AttributeError: 'list' object has no attribute 'get'` (`_call`, :173) |
| `{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":["x"]}}` (or `{"name":{}}`) | `TypeError: cannot use 'list' as a dict key` (`_call`, :174) |
| a `tools/call` with `"cwd":"a\u0000b"` or `"files":["a\u0000b"]` | `ValueError: embedded null character` from `subprocess` (only `OSError` is caught, :182) |

Repro (Git Bash):

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":[1]}' \
  '{"jsonrpc":"2.0","id":2,"method":"ping"}' | python mcp/server.py; echo "exit=$?"
```

Actual: no output for either id, a traceback on stderr, `exit=1`.

Expected: `-32602` (invalid params) for the first three and an `isError`
result (or `-32602`) for the NUL byte. The `ping` gets its `{}` reply and the
server keeps running, as it already does for malformed JSON (`-32700`) and
non-object messages (`-32600`).

## Why

`handle()` passes `message.get("params") or {}` to the method without checking
that it is an object. `_call` uses `name` as a dict key before checking that it
is a string. `_call` catches only `OSError`, but `subprocess` raises
`ValueError` for an embedded NUL in argv or cwd.

## What changed

Resolved: params/arguments/name are type-checked (-32602), NUL bytes and any handler exception answered instead of raised, mcp v0.1.2.
