# mcp Decisions

## 2026-10-29: a 60 s wall-clock limit per tool call (v0.1.2)

The server reads stdin only between calls, so one CLI that never returns
(xread on `CON`, a git lock wait) left every later request unanswered and
stdin EOF unread. ADR 0004 does not cover this; it is adapter behaviour.

- `run_tool` waits `CALL_TIMEOUT = 60` seconds, then kills the child and
  returns its partial stdout+stderr plus one line, `mcp: <tool> killed after
  60s`, with `isError: true`. That line is the only adapter-written text in
  a result, the same kind as the `OSError` text for a missing `cwd`.
- 60 s matches common MCP client request timeouts: past it the client has
  usually given up already. A constant, not an env var, so the suite's env
  list (AGENTS.md) is unchanged.
- After the kill, the pipes are drained for at most 5 s. A grandchild (rg,
  git) that holds a pipe cannot wedge the server; that call's output is lost.
- Not done: reading `notifications/cancelled` or EOF during a call (that
  would need a reader thread), and killing the child when the server itself is
  killed (Windows job objects / POSIX process groups). Both are bounded by the
  limit only. Revisit if a client reports either one.
