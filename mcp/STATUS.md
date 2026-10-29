# mcp Status

Implemented (v0.1.1) and passing tests: 22, 2026-10-29.

- `server.py` is a single-file, stdlib-only MCP stdio server for the core four
  (`docs/decisions/0004`). Each tool call shells out to
  `tools/<name>/<name>.py` and returns its stdout verbatim.
- Schema cost: the four tool definitions in `tools/list` measure **674 tokens**
  with `tokq` (bytes/3.7 heuristic). `test_schema_token_budget` fails above
  800.
- Not registered anywhere by this repo. Registration is per agent and uses an
  absolute path (see README).
- Not yet measured: whether agents actually reach for the MCP entries more
  often than the bare CLIs. That is the claim ADR 0004 rests on.
