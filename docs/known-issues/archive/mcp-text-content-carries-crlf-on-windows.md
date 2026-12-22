# ISS — mcp: xread, structo and gitbrief text arrives with CRLF line ends on Windows

**RESOLVED 2026-12-22 (xread v0.8.3, structo v0.9.1, gitbrief v0.5.1).** Each CLI pins stdout
to `newline="\n"`, as sgrep does; the adapter is unchanged.

Status: fixed
Opened: 2026-10-29
Fixed: 2026-12-22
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

Triaged 2026-10-29 (fix3-misc): **won't fix in the adapter.** Confirmed at
the CLI: `python tools/xread/xread.py mcp/server.py --lines 1-1 | od -c`
shows `\r\n`, so the adapter passes through what the CLI writes. Stripping
`\r` in `server.py` would break ADR 0004's byte-identical passthrough, and it
would also eat a real `\r` from a CRLF source file. The fix is the sgrep
v0.7.0 one-liner (`sys.stdout.reconfigure(..., newline="\n")` at the stdout
pin) in **xread, structo and gitbrief**. Those files were outside the fix3-misc
scope and were being edited by parallel sessions. This issue stays open and
re-scoped to those three CLIs. Each gets a regression test that piped output
has no `\r\n` on Windows.
