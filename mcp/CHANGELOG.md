# mcp Changelog

- 2026-10-29: v0.1.3 - **Invalid envelopes are rejected.** A request with a
  null, boolean, float or object `id`, or a missing or non-`"2.0"`
  `jsonrpc`, was answered as valid (a null-id `tools/call` ran the tool).
  Each now gets `-32600 invalid request` with `id: null`. **A bad `cwd` names
  itself**: `mcp: cwd: Z:/nope/nope: not a directory` instead of a bare
  `[WinError 267] The directory name is invalid`. Schemas are unchanged.
  8 new tests (45 total).
- 2026-10-29: v0.1.2 - **One bad message no longer kills the server.**
  Non-object `params`/`arguments`, a non-string tool name and a NUL byte now
  get -32602 or isError, and any other exception in a handler -32603. Argument
  types (and the gitbrief `view` enum) are checked against the schema, so
  `1`/`"false"`/a bare string are -32602 and never a reshaped argv. Option
  values go as one argv item (`--query=-x`, `-n5`), so values starting with
  `-` reach the CLI. gitbrief `args` follow `--`. Each call is killed after
  60 s with its partial output and isError (mcp/DECISIONS.md). Schemas
  unchanged (674 tokens). 37 tests.

- 2026-10-29: v0.1.1 - **gitbrief says `n`/`grep`/`author` are log-only.** They
  sat at the top level of the schema, so `{"n": 3}` with no view (or another
  view) looked valid but always failed with gitbrief's own usage error. The
  tool description now says "n/grep/author: log only" (+7 tokens, 674 total).
  Behaviour is unchanged, and a new test pins it (22 total).

- 2026-10-29: v0.1.0 - **First build of `docs/decisions/0004`.** An MCP stdio
  server exposes `xread`, `sgrep`, `structo` and `gitbrief` as thin
  passthroughs to their CLIs: verbatim stdout, the CLI's own output on error
  with `isError: true`, and an optional `cwd` (default: the server's
  directory). Unknown arguments are rejected in code rather than with
  `additionalProperties`, which keeps the four schemas at 667 tokens (tokq,
  bytes/3.7). Tests cover the subprocess handshake, CLI parity, error paths and
  a schema token budget of 800.
