# ISS — budget tests fail under long checkout paths

Status: open
Opened: 2026-10-29
Fixed: —

## What broke

From the worktree `G:\DataExtremes\Code\LLM-tools\.claude\worktrees\mcp-adapter-3a0516`,
`python scripts/test_all.py` reports 3 failures in suites the change never
touched. The same suites pass from `G:\DataExtremes\Code\LLM-tools`.

```
repomap    FAIL  2 failed, 33 passed
structo    FAIL  1 failed, 87 passed
  FAILED tests/test_repomap.py::test_budget_degrades_in_order_and_stays_within
  FAILED tests/test_repomap.py::test_tree_only_keeps_tree
  FAILED tests/test_structo.py::test_budget_csv_drops_samples_then_detail

E       AssertionError: assert 352 <= 351
E       AssertionError: assert 47 <= 45   (structo, --max-tokens 45)
```

## Why

Both tools print the input's absolute path in their header line
(`repomap G:\…\tests\fixtures\repo`, `structo G:\…\sample.csv — format: csv`).
Verified: the only difference between the passing and failing runs is the
checkout path. The tests use small fixed budgets (45 and 110 tokens). The
47-character `.claude\worktrees\<name>` prefix in the header costs enough
that the output overshoots by 1–2 tokens, or the ladder drops further than
the test expects. Not verified: how each tool's ladder accounts for the
header. Every session-spawned worktree hits this.

Unknown: whether the fix belongs in the tests (relative fixture paths or
budgets offset by the header's cost) or in the tools (the header should
count against the budget, or degrade).

## What changed

Nothing yet. Filed from the MCP adapter build (2026-10-29), which ran the full
suite from a worktree.
