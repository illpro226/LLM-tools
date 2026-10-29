# ISS — mcp: xread, structo and gitbrief text arrives with CRLF line ends on Windows

Status: open
Opened: 2026-10-29
Fixed: —
Severity: papercut (token waste; the adapter is byte-identical to the CLI, as designed)

## What broke

On Windows, each line of xread, structo and gitbrief output in a `tools/call`
result ends in `\r\n`, which JSON-encodes as `\r\n` (4 extra bytes per line,
read by the model). sgrep's output ends in `\n`, because sgrep v0.7.0
reconfigures stdout with `newline="\n"`
(`archive/sgrep-files-only-emits-crlf-paths-on-windows.md`).

```
{"…","text": "== mcp/server.py:1-3 ==\r\n#!/usr/bin/env python3\r\n\"\"\"MCP stdio server …\r\n\r\n"}
{"…","text": "branch claude/audit-mcp-4d26a7 (no upstream)\r\n\r\nworking tree clean\r\n…"}
```

The MCP text is byte-identical to the piped CLI output
(`xread --lines 1-2 u.txt | od -c` shows `\r\n` too), so this is not an
adapter divergence. It also hides a file's own line endings: an LF line in
the source comes back as `\r\n`.

Repro:

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"xread","arguments":{"files":["mcp/server.py"],"lines":"1-3"}}}' | python mcp/server.py
```

Expected: `\n`, as sgrep already does. The fix belongs in the CLIs (the
sgrep `newline="\n"` reconfigure), not in the adapter, which must not reformat
(ADR 0004).

## Why

Python text-mode stdout translates `\n` to `\r\n` on Windows. Only sgrep and
structo's `--select` path (`_relax_stdout(newline="\n")`) opt out.

## What changed
