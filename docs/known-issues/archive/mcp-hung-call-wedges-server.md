# ISS — mcp: one hung tool call wedges the server, ignores cancel and stdin EOF, and orphans the child

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: bug (mcp v0.1.1)

## What broke

`run_tool` calls `subprocess.run` with no timeout, inside the single
read-dispatch loop. A CLI that never returns blocks the whole server:

1. `ping` and every other request after the hung call go unanswered.
2. `notifications/cancelled` for the hung request is never read, because the
   loop is blocked.
3. Closing stdin, the MCP stdio shutdown signal, does not stop the server.
4. Killing the server leaves the CLI child running.

A real trigger on Windows: xread with the console device as its file. structo
refuses it (`structo: not a file: CON`), but xread opens it and blocks reading
the console.

Repro (Python driver, Windows):

```python
p = subprocess.Popen([sys.executable, "mcp/server.py"], stdin=PIPE, stdout=PIPE, stderr=PIPE)
p.stdin.write(b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"xread","arguments":{"files":["CON"],"lines":"1-2"}}}\n')
time.sleep(3)
p.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/cancelled","params":{"requestId":1}}\n'
              b'{"jsonrpc":"2.0","id":2,"method":"ping"}\n')
p.stdin.close(); time.sleep(4); print(p.poll())   # None
p.kill()   # the xread child stays alive
```

Actual: no reply to id 1 or id 2, `poll()` is `None` four seconds after stdin
closed, and the python child appears in `tasklist` after the server is killed
(it had to be ended with `taskkill /PID … /F`). `files: ["CONIN$"]` behaves the
same.

Expected: a wall-clock limit per call, returned as `isError` with what is
known. Cancel and stdin EOF should end the child. At a minimum, killing the
server must not leave an orphan. The xread side (opening a device file) is an
xread issue, but any slow call (a large `sgrep` with `max_tokens: 0`, a git
lock wait) has the same effect on the adapter.

## Why

server.py:132: `subprocess.run(...)` has no `timeout`, and the loop reads
stdin only between calls (:244).

## What changed

Resolved: 60 s per-call limit kills the child and returns its partial output with isError (mcp/DECISIONS.md); cancel/EOF during a call and orphan-on-server-kill remain bounded by the limit only, mcp v0.1.2.
