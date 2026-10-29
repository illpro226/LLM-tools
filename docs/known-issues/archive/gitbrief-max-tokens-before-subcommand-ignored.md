# ISS — gitbrief ignores `--max-tokens` placed before a subcommand

Status: resolved
Severity: bug
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

`gitbrief --help` lists `--max-tokens` as a top-level option, but when it
comes before a subcommand the value is silently replaced by the default
(2000). Only the position after the subcommand works.

Repro (any repo with a commit that touches many files; here 1500 files):

```
$ gitbrief --max-tokens 50 show HEAD~300 | tail -1
(… 1218 more files, +17052 -14616, for --max-tokens 2000)
$ gitbrief --max-tokens 50 show HEAD~300 | wc -c
8263                       # same as with no flag at all

$ gitbrief --max-tokens 1 log -n 5
4a356bb commit number 300 …
… (all 5 lines)
$ gitbrief log --max-tokens 1 -n 5
4a356bb commit number 300 …
(… 4 more commits elided for --max-tokens)
```

Same for `hunks` and `pr`. The default view (no subcommand) honours it.
Expected: either position applies the cap, or the top-level one is
rejected; never a silent fallback to the default, which reads as "the cap
was applied" while serving 40× the asked-for output.

## Why

`main()` builds a `common` parent parser holding `--max-tokens` with
`default=DEFAULT_MAX_TOKENS` and attaches it to the top-level parser
**and** to every subparser (`parents=[common]`). argparse lets the
subparser's default overwrite the namespace value the top-level parser
already set, so a top-level `--max-tokens` is lost whenever a subcommand
follows. (`gitbrief.py` `main`, the `sub.add_parser(..., parents=[common])`
calls.)

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: the subcommands' copy of `--max-tokens` has no default, so a top-level value survives; gitbrief v0.4.2
