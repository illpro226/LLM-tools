# ISS — mcp: argument types are never checked, so a wrong type silently changes the CLI call

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: bug (mcp v0.1.1)

## What broke

`_check_args` checks only unknown and missing keys. The schema's `type`s are
never enforced, and `_flags`/`build_argv` stringify whatever arrives. Models
often send `"false"`, `1` or a bare string where the schema asks for a boolean
or an array. When they do, the argv changes shape, sometimes with no error:

| arguments | argv built | result |
|---|---|---|
| sgrep `{"pattern":"PROTOCOL_VERSIONS","paths":["mcp"],"ignore_case":1}` | `-i 1 -- PROTOCOL_VERSIONS mcp` | **isError false**. The search runs for the pattern `1`, with `PROTOCOL_VERSIONS` read as a path: `== mcp/tests/test_server.py (22 matches) == …:44: self.next_id += 1` |
| sgrep `{… "files_only":"false"}` | `--files-only false -- PROTOCOL_VERSIONS mcp` | `sgrep: rg failed: rg: PROTOCOL_VERSIONS: IO error … (os error 2)`. The pattern became a path. |
| xread `{"files":["mcp/server.py"],"lines":"20-22","scope":"true"}` | `--scope true -- …` | `xread: true: No such file or directory` |
| xread `{"files":["mcp/server.py"],"headings":0}` | `--headings 0 -- …` | `xread: error: unrecognized arguments: -- mcp/server.py` (0 is not `False`, so it is not skipped) |
| gitbrief `{"view":"show","args":"AGENTS.md"}` | `show A G E N T S . m d` | `gitbrief: error: unrecognized arguments: G E N T S . m d`. The string is iterated character by character (server.py:118). |
| xread `{"files":["mcp/server.py"],"query":["a","b"]}` | `--query a --query b` | argparse keeps the last value. `a` is dropped without an error. |
| tools/call `"arguments": ""` or `"arguments": []` | treated as `{}` (`or {}`, :176) | runs with no arguments. A non-empty list does get `-32602 arguments must be an object`. |

Repro (Git Bash, from the repo root):

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"sgrep","arguments":{"pattern":"PROTOCOL_VERSIONS","paths":["mcp"],"ignore_case":1}}}' | python mcp/server.py
```

Expected: a type mismatch returns `-32602`, as `mcp/README.md` § Protocol
promises ("Unknown tools and bad arguments return -32602"), and never
reaches the CLI as a reshaped argv. The checker is a small one: a `type`
check per property against `_SCHEMAS`, which stays stdlib-only.

## Why

`_check_args` (server.py:142) never reads `properties[k]["type"]`. `_flags`
treats any value that is not `True`/`False`/`None`/a list as a flag value, and
any list as a repeated flag. `build_argv` iterates the gitbrief `args` value
whatever its type.

## What changed

Resolved: _check_args enforces each property type and the view enum (-32602), mcp v0.1.2.
