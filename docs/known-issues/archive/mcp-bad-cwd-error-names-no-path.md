# ISS — mcp: a nonexistent `cwd` returns a bare OS error that names no path

Status: open
Opened: 2026-10-29
Fixed: —
Severity: papercut

## What broke

A `tools/call` whose `cwd` does not exist, or names a file, returns the
`OSError` string alone:

```
{"name":"gitbrief","arguments":{"cwd":"Z:/nope/nope"}}
-> {"content": [{"type": "text", "text": "[WinError 267] The directory name is invalid"}], "isError": true}
```

The text gives no path and no argument name. On Windows the wording ("directory
name is invalid") also hides that the directory is missing. A model that
passed several path-like arguments cannot tell which one failed. No CLI
produces this text, so it is the one adapter-authored error (ADR 0004: "fail
with the CLI's own exit text rather than an adapter-invented message").

Repro:

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"gitbrief","arguments":{"cwd":"Z:/nope/nope"}}}' | python mcp/server.py
```

Expected: the text names the argument and the path, e.g.
`cwd: Z:/nope/nope: not a directory`. `str(exc)` drops `exc.filename`
here because `subprocess` raises with no filename.

## Why

server.py:182–183 return `str(exc)` for any `OSError` from `subprocess.run`.

## What changed

Resolved: an `OSError` with a `cwd` that is not a directory now reads `mcp: cwd: <path>: not a directory`; other OS errors keep `str(exc)`; mcp v0.1.3
