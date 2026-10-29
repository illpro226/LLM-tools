# ISS — mcp: option values that start with `-` cannot be sent, though the CLI accepts them

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: bug, a CLI-parity break (mcp v0.1.1; ADR 0004 says "behavior differences between the CLI and the MCP surface are bugs")

## What broke

`_flags` emits each option as two argv items (`--query`, `-flags`), so argparse
reads a value with a leading `-` as a new option:

| arguments | output (isError true) |
|---|---|
| xread `{"files":["mcp/server.py"],"query":"-flags"}` | `xread: error: argument --query: expected one argument` |
| xread `{"files":["mcp/server.py"],"symbol":["-x"]}` | `xread: error: argument --symbol: expected one argument` |
| gitbrief `{"view":"log","grep":"-fix","n":2}` | `gitbrief log: error: argument --grep: expected one argument` |

The same values work from the CLI with the `=` form:

```
$ python tools/xread/xread.py --query=-flags mcp/server.py --max-tokens 30
no blocks match "-flags" in mcp/server.py
```

Repro:

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"xread","arguments":{"files":["mcp/server.py"],"query":"-flags"}}}' | python mcp/server.py
```

The same applies to `author`, `lines`, `format`, `path` and `select`. A
`--query "--max-tokens"` reads as a flag. The `--` added before positionals
(server.py:126) covers positionals only.

Expected: values starting with `-` reach the CLI as values. Emitting long
options as `--flag=value` would do it; the short ones (`-t`, `-g`, `-C`,
`-n`) take an attached value (`-tpy`).

## Why

server.py:107 builds `[flag, str(value)]`, two argv items.

## What changed

Resolved: option values are one argv item (--flag=value, -n5), mcp v0.1.2.
