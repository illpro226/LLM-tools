# Token cost map

Where a Claude Code session's tokens actually go, measured from transcripts.
Read it before proposing a token-saving change; re-run
`python scripts/token_audit.py` after one and update this page. For one
session's prefix, `python scripts/prefix_breakdown.py [SESSION]`.

Measured 2026-10-09 over 137 sessions and 15.7k API calls (2026-08-23 to
2026-10-09, Opus 5 family, 100 desktop / 37 CLI sessions). Unit: input-token
equivalents — cache read 0.1, 1h cache write 2.0, output 5. API usage counts
are exact. Content sizes are chars/3.7 and **undercount about 2×** (measured
context growth was 2.06× the estimated item sizes), so item shares below are
lower bounds; their ranking holds.

## By billing category

| Category | Share |
|---|---|
| Cache reads — the whole context, re-read on every call | 71% |
| Cache writes (1h TTL, priced 2×) | 17% |
| Output | 12% — thinking is 39% of output tokens, 4.6% of total |

## By cause

| Cause | Share | Lever |
|---|---|---|
| Fixed prefix (system prompt, tool schemas, listings) re-read every call | 25% | disable tools, plugins, connectors a project never uses |
| Content added after the first call (tool results, the agent's own inputs) | ≥29% | the suite; Edit over Write |
| Re-caching the whole context after >60 min idle (52 events) | 5.1% | `/clear` or a new session after a break |
| Re-caching after a model switch or a mid-session prefix change (16 events) | 1.2% | keep one model per session |
| Guard-hook denials — one extra full-context call each (612) | 2.5% | [known issue](../known-issues/guard-denials-cost-a-round-trip.md) |
| Unattributed — mostly the content-size undercount | ~28% | — |

Cost scales with context size × calls left. 73% of all cache reads happened
while context was over 200k tokens. Sessions ran a median of 80 calls (p90 250)
and ended at a median of 162k context (p90 435k).

Clearing after a committed task, at the first human turn after a `git commit`
where the previous reply asked nothing and offered nothing: 149 boundaries, an
estimated **13% net** saving (16% counting every post-commit turn). This rule went into
the global `CLAUDE.md` on 2026-10-09.

## Fixed prefix

The median first call was 75k tokens in the desktop app and 55k in the CLI.
Every 10k removed saves about 3.4% of total cost. Calls are 7 weeks of
`tool_use` blocks, subagents included. "Removed" is measured with
`scripts/prefix_breakdown.py` on fresh `claude -p` sessions, one switch set at
a time; "user" means `~/.claude/settings.json`, "local" means LLM-tools'
`.claude/settings.local.json`.

| Part | Tokens per call | Share of total | Calls | Switch, 2026-10-09 | Removed |
|---|---|---|---|---|---|
| `Artifact` tool schema | 16.0k | 5.1% | 26 | `CLAUDE_CODE_DISABLE_ARTIFACT=1`, user | 15.0k |
| Skill listing | 8.1k | 2.8% | 1 across 48 plugin/synced skills | `syncClaudeAiPlugins` and `syncClaudeAiSkills: false`, five `skillOverrides: "off"`, local | 7.4k of 8.7k |
| Deferred-tool name list (connectors) | 7.5k | 2.6% | 8, all Resend/Gmail/Context7 | `disableClaudeAiConnectors: true`, user | 1.9k CLI; ~3k desktop, not yet measured |
| Built-in browser tools | 8.2k | 2.1% | 1,087 | kept (no documented switch either) | — |
| `PowerShell` tool | 4.5k | 1.4% | 559 vs Bash's 9,928 | `CLAUDE_CODE_USE_POWERSHELL_TOOL=0`, user | 4.7k |
| `CLAUDE.md` files + memory | 3.9k | 1.3% | — | — | — |
| System prompt | 3.6k | 1.2% | — | — | — |
| `ScheduleWakeup` tool | 2.2k | 0.7% | 0 | bare `deny`, with `Cron*` and `RemoteTrigger`, local | 2.2k |
| MCP server instructions | 2.0k | 0.7% | — | goes with the connectors | 0.9k CLI |
| ~20 smaller tool schemas | — | ~7% | 0 for those denied | bare `deny`: `SuggestPluginInstall`, `mcp__visualize`, `mcp__computer-use`, `mcp__scheduled-tasks`, local | desktop only, ~2.8k est. |

**Result.** Same one-line prompt, fresh CLI session in an LLM-tools worktree:
first call **52.9k → 21.7k** (−59%), about 10% of total cost by the rate
above. The user-level switches alone gave 30.7k (measured in a workspace where
project settings were not loaded). The desktop first call was 80.0k before;
the after figure waits for the first new desktop session. Expected: ~55k with
only the user-level switches, ~42k once the LLM-tools local switches are in
the base checkout too.

What each switch actually does — checked against the docs, the settings
schema inside the binary (2.1.295), and a run:

- A bare tool name in `permissions.deny` (`"ScheduleWakeup"`, `"mcp__visualize"`)
  removes the schema from the request, not just the call. A scoped rule such
  as `Bash(rm *)` does not.
- Artifact is all-or-nothing per user. Off in user settings (`enableArtifact:
  false` or the env var) wins; a project's `.claude/settings.local.json` can
  only turn it off. Tested: a local `CLAUDE_CODE_DISABLE_ARTIFACT=0` left it off.
- `syncClaudeAiPlugins` and `syncClaudeAiSkills: false` hide what claude.ai
  syncs (the `design`, `engineering`, `fastly-agent-toolkit` and
  `cowork-plugin-management` plugins, and the `anthropic-skills:*` skills). In
  `.claude/settings.local.json` they hide it for that workspace only; they are
  ignored in `.claude/settings.json`. In user settings, the synced plugins are
  moved to `~/.claude/plugins/.trash`. `skillOverrides` does not reach plugin
  skills.
- Plugin MCP servers that still need sign-in cost only the "needs
  authentication" notice (~0.2k); they leave with their plugin.
- `deniedMcpServers` matches connector display names (`"claude.ai Stripe"`),
  not the connector ids the desktop app shows. Entries by id match nothing.
- A desktop worktree copies the base checkout's `.claude/settings.local.json`
  when it is created. A session inside a worktree cannot edit the base copy.

## Content after the first call (lower bounds)

| Item | Count | Share |
|---|---|---|
| `Read` results | 1,941 | 6.5% |
| `Write` inputs — the agent's own file content (1,048 tok/call) | 1,163 | 3.8% |
| Bash command text | 9,870 | 3.7% |
| `Edit` inputs (260 tok/call) | 2,484 | 1.8% |
| `sed -n` ranged reads | 998 | 1.0% |
| Assistant text | 5,087 | 1.0% |
| All nine suite tools' output combined | 1,939 | 1.7% |

The suite's own output is under 2% of cost. Shrinking CLI output, the job the
suite was built for, is no longer where the tokens go (consistent with `0003`).

## Effort

| Effort | Calls | Output tok/call | Thinking share of output |
|---|---|---|---|
| medium | 10,916 | 621 | 28% |
| max | 3,057 | 1,284 | 58% |
| xhigh | 1,394 | 1,006 | 41% |
| high | 311 | 581 | 42% |

## Levers, ranked by measured payoff

| Lever | Est. saving | State |
|---|---|---|
| Clear the session after a committed, self-contained task | ~13% | rule added 2026-10-09 |
| New session (or `/clear`) instead of resuming a long one after >60 min | ~5% | habit; nothing enforces it |
| Remove unused schemas and listings from the prefix | ~3.4% per 10k | done 2026-10-09: −31k in CLI (~10%); desktop not yet measured |
| Guard: allow short whole-file reads, rewrite exact mappings instead of denying | ≤2.5% | built 2026-10-09; re-measure |
| Medium effort for routine work | ~2% | per session |
| `Edit` rather than `Write` for existing files | <2% | habit |
