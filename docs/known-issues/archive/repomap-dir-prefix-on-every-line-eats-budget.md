# ISS — repomap repeats DIR on every outline line, so an absolute DIR gets far fewer outlines

Status: resolved
Opened: 2026-10-29
Fixed: 2026-10-29
Severity: bug

## What broke

The same directory under the same default budget (3000), named relatively and
then absolutely, from the repo root:

```
$ repomap tools/repoindex | tail -2
(… 7 lower-ranked file outlines dropped for --max-tokens 3000)
(fixture directories folded for --max-tokens 3000)

$ repomap "G:/DataExtremes/Code/LLM-tools/.claude/worktrees/audit-sgrep-repomap-23ac3b/tools/repoindex" | tail -2
(signatures dropped for --max-tokens 3000; 7 of 26 outlines shown)
(fixture directories folded for --max-tokens 3000)
```

Relative: 19 of 26 outlines with signatures. Absolute: 7 of 26 and no
signatures. Agents often pass absolute paths, so they get the degraded map.

The ladder's floor also grows with the length of DIR, so it does not meet
small caps. With the 109-character fixture path from
`tests/fixtures/repo`:

```
budget 1   -> 121 tokens
budget 20  -> 121 tokens
budget 110 -> 122 tokens
```

The output has no note that the cap was not met.

## Why

`DIR` is printed three ways (`tools/repomap/repomap.py:694-698,842`, `:672`):
in the header (`repomap <DIR> — …`), as the tree root (`<DIR>/`), and as
`prefix`. `_file_block` prepends `prefix` to the file header and to **every
symbol line** (`dpath = prefix + f["rel"]`). A 70-character absolute prefix
adds ~18 tokens to each outline line. This is also the repomap half of the
root cause of `budget-tests-fail-under-long-checkout-paths.md`.

Expected: outline lines are relative to DIR (DIR named once in the header),
or the prefix is printed once per file block. The `path:line` invariant needs a
followable reference, and `xread` can be pointed at DIR plus the relative path.
The floor should be O(1), not O(len(DIR)).

## What changed

Nothing yet. Filed from the 2026-10-29 sgrep/repomap audit.

Resolved: outline paths are relative to DIR, which the header names once (ADR-009), and the estimate rounds up; pinned by test_absolute_dir_gets_the_same_map_as_relative, repomap v0.6.0.
