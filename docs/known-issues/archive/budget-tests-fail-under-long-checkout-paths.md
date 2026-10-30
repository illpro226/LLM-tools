# ISS — budget tests fail under long checkout paths

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29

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

**repomap root cause (2026-10-29 audit, verified):** this is not only the
header. The tests pass an absolute fixture path (`REPO` is built from the
absolute `__file__`), and repomap prints DIR three times: in the header, as
the tree-root line, and as a prefix on **every outline line**
(`_file_block`: `dpath = prefix + f["rel"]`). The ladder's tree-only floor
(depth 1, one entry per directory) still carries the header and the root
line, so its size is O(len(DIR)). From this worktree (a 109-character
fixture path) the floor is ~121 tokens for every budget from 1 to 110. That
breaks `est(capped) <= budget` near 90–110 and forces the cap-1 tree in
`test_tree_only_keeps_tree`, which elides `util.py`. From
`tests/fixtures` with the relative path `repo`, the same `--max-tokens 110`
run fits the tree and one outline. This is a real tool issue, not just a
test one, filed as `repomap-dir-prefix-on-every-line-eats-budget.md`.
Fixing it there (paths relative to DIR, DIR named once) would also make
these tests independent of the checkout path. structo's half was not
examined in this audit.

Unknown (structo): whether the fix belongs in the tests (relative fixture paths or
budgets offset by the header's cost) or in the tools (the header should
count against the budget, or degrade).

## What changed

Nothing yet. Filed from the MCP adapter build (2026-10-29), which ran the full
suite from a worktree.

Resolved: repomap no longer repeats DIR per line and its estimate rounds up (repomap v0.6.0); structo needed only the test change already made in v0.8.1 (relative fixture path; its header names the path once, so the floor is not O(lines)). `python scripts/test_all.py` passes from a .claude/worktrees checkout (673 tests).
