# ISS — mcp: invalid request ids and a missing or wrong `jsonrpc` field are accepted

Status: open
Opened: 2026-10-29
Fixed: —
Severity: papercut (protocol conformance)

## What broke

MCP (2025-06-18, Basic › Messages) says a request id "MUST be a string or
integer" and "MUST NOT be null". JSON-RPC 2.0 requires `"jsonrpc":"2.0"`. The
server answers all of these as valid requests and echoes the id:

```
{"jsonrpc":"2.0","id":null,"method":"ping"}   -> {"jsonrpc": "2.0", "id": null, "result": {}}
{"jsonrpc":"2.0","id":true,"method":"ping"}   -> {"jsonrpc": "2.0", "id": true, "result": {}}
{"jsonrpc":"2.0","id":{"a":1},"method":"ping"} -> {"jsonrpc": "2.0", "id": {"a": 1}, "result": {}}
{"jsonrpc":"2.0","id":1.5,"method":"ping"}    -> {"jsonrpc": "2.0", "id": 1.5, "result": {}}
{"id":1,"method":"ping"}                      -> {"jsonrpc": "2.0", "id": 1, "result": {}}
{"jsonrpc":"1.0","id":1,"method":"ping"}      -> {"jsonrpc": "2.0", "id": 1, "result": {}}
```

A null-id `tools/call` also runs the tool. Its reply carries `id: null`,
which a client cannot match to a request.

Repro:

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":{"a":1},"method":"ping"}' | python mcp/server.py
```

Expected: `-32600 invalid request` (id null) for each of these. No real
client sends them, so the severity is low. They are listed because ADR 0004
asks for a tight surface.

## Why

`handle()` (server.py:209) treats any message with an `id` key as a request,
and never reads `jsonrpc`.

## What changed

Resolved: `handle()` answers a missing/wrong `jsonrpc` or a null/bool/float/object id with `-32600 invalid request`, id null; mcp v0.1.3
