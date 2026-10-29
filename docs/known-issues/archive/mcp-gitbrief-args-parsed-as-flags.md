# ISS — mcp: gitbrief `args` are parsed as flags, so a path starting with `-` is unreachable

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: bug (mcp v0.1.1)

## What broke

For xread, sgrep and structo, `build_argv` puts `--` before the positionals.
For gitbrief it returns early (server.py:117–118) and appends `args` with no
separator. So:

- A file whose name starts with `-` cannot be shown. In a repo with a modified
  `-x.md`:
  - MCP `{"view":"show","args":["-x.md"]}` gives
    `gitbrief show: error: the following arguments are required: FILE|COMMIT`
  - MCP `{"view":"hunks","args":["-x.md"]}` gives
    `gitbrief: error: unrecognized arguments: -x.md`
  - CLI `gitbrief show -- -x.md` prints the diff (`diff --git a/-x.md b/-x.md …`).
- `args` can inject flags the schema does not offer.
  `{"view":"pr","args":["-h"]}` returns the `gitbrief pr` help text with
  isError false. `{"view":"hunks","args":["--max-tokens","1"]}` is accepted
  as a budget.

Repro (Git Bash):

```bash
mkdir /tmp/r && cd /tmp/r && git init -q && echo a > ./-x.md && git add -- -x.md \
  && git -c user.name=t -c user.email=t@t commit -qm i && echo b >> ./-x.md
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"gitbrief","arguments":{"view":"show","args":["-x.md"]}}}' \
  | python TOCH_PATH_LLM_TOOLS_MCP_SERVER
```

Expected: the same as the CLI with `--`, i.e. append `--` before `args` when a
view is given.

## Why

server.py:117–118 skip the `--` that the other tools get at :127.

## What changed

Resolved: gitbrief args follow `--` when a view is given, mcp v0.1.2.
