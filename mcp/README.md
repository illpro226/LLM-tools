# mcp — the core four as MCP tools

An MCP stdio server (`server.py`, stdlib only) that puts `xread`, `sgrep`,
`structo` and `gitbrief` in an agent's tool menu, next to its built-in read and
search tools (`docs/decisions/0004`). Use it with agents that have no hooks,
where the bare CLI names on PATH lose to the built-ins mid-task.

It is a thin passthrough. Each call becomes the CLI's flags, runs
`tools/<name>/<name>.py` under the server's own interpreter, and returns the
CLI's stdout verbatim. A nonzero exit returns the CLI's stdout and stderr with
`isError: true`. Defaults, budgets (`max_tokens`, 0 = unbounded) and exit text
are the CLI's own: see each tool's `--help`. Any difference from the CLI is a
bug.

## Tools and arguments

| tool | arguments → CLI |
|---|---|
| `xread` | `files`* (list), `symbol` (list), `lines`, `scope`, `query`, `top`, `headings`, `max_tokens` |
| `sgrep` | `pattern`*, `paths` (list), `ignore_case`, `fixed_strings`, `word`, `type` (list), `glob` (list), `context`, `files_only`, `counts_only`, `no_collapse`, `max_tokens` |
| `structo` | `file`*, `format`, `path`, `raw`, `select`, `sample`, `max_tokens` |
| `gitbrief` | `view` (hunks/show/log/pr; none = summary), `args` (the view's positionals), `n`/`grep`/`author` (all three log only), `max_tokens` |

`*` = required. Each tool also takes an optional `cwd`. Left out: `sgrep
--plain`/`--config`/`--rg` (they serve pipes and setup, not an agent's
reads) and structo's stdin input (the server's stdin carries the protocol).

## Working directory

Tools run in the **server process's working directory**, which is the
directory the client launched it from. In Claude Code and Codex that is the
project, so relative paths and `gitbrief` work as they do in a shell. A call
can pass `cwd` to run somewhere else, for example in a client that launches
servers from a fixed directory. There is no other state and no config.

## Register it

Use an absolute path. The server finds the tools relative to its own file, so
it can run from any directory.

```bash
claude mcp add llm-tools -- python TOCH_PATH_LLM_TOOLS_MCP_SERVER
```

Generic `mcpServers` config (Claude Desktop, Cursor and other clients):

```json
{
  "mcpServers": {
    "llm-tools": {
      "command": "python",
      "args": ["TOCH_PATH_LLM_TOOLS_MCP_SERVER"]
    }
  }
}
```

`TOCH_PATH_LLM_TOOLS_MCP_SERVER` is the absolute path to this file's sibling
`server.py`, e.g. `G:/DataExtremes/Code/LLM-tools/mcp/server.py`. `sgrep`
still needs `rg` on the server's PATH.

## Protocol

JSON-RPC 2.0, one message per line. It handles `initialize`, `ping`,
`tools/list` and `tools/call`, and accepts and ignores notifications. Protocol
versions are `2025-06-18`, `2025-03-26` and `2024-11-05`. A supported request
is echoed back, and anything else gets the newest. Unknown methods return
-32601. Unknown tools and bad arguments (unknown keys, wrong types, non-object
params) return -32602. A call still running after 60 s is killed and returns
its partial output with isError (DECISIONS.md). Bad JSON returns -32700.
Only protocol messages go to stdout.

Try it by hand:

```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | python mcp/server.py
```

Tests: `cd mcp && python -m pytest`. They also run in `scripts/test_all.py`.
