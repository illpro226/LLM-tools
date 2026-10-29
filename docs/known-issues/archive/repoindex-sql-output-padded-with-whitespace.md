# ISS — `repoindex sql` pads every cell to the widest value; multi-line cells blow it up

Status: open
Opened: 2026-10-29
Fixed: —
Severity: papercut (token waste)

## What broke

The table renderer pads each column to its widest value, measured across
the full text of multi-line cells. Every line carries trailing spaces out to
that width:

```
repoindex sql "select sql from sqlite_master" | wc -c          # 6022
repoindex sql "select sql from sqlite_master" | tr -d ' ' | wc -c   # 2135
```

About 65% of the output is spaces, including a dashes rule about 270
characters wide. Single-line queries pad every row to the longest
qualname, too, and short cells get trailing spaces (`88      `,
`1      `).

Expected: no trailing whitespace. Multi-line cells are measured per line,
or emitted without alignment. `sqlite_master` is the natural way for an
agent to discover the schema (`pragma table_info` is rejected as a write),
so this hits the first query of a session.

## Why

Column widths come from `len(str(value))` over whole cell values, and
every cell is `ljust`-padded, the last column included.

## What changed

Nothing yet. Found in the 2026-10-29 audit.

Resolved: cells split into lines and measured per line, last column unpadded, every line rstripped; the sqlite_master repro went from 6022 to 2423 bytes with no trailing whitespace, repoindex v0.1.13
