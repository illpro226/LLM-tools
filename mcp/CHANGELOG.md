# mcp Changelog

- 2026-10-29: v0.1.0 - **First build of `docs/decisions/0004`.** An MCP stdio
  server exposes `xread`, `sgrep`, `structo` and `gitbrief` as thin
  passthroughs to their CLIs: verbatim stdout, the CLI's own output on error
  with `isError: true`, and an optional `cwd` (default: the server's
  directory). Unknown arguments are rejected in code rather than with
  `additionalProperties`, which keeps the four schemas at 667 tokens (tokq,
  bytes/3.7). Tests cover the subprocess handshake, CLI parity, error paths and
  a schema token budget of 800.
