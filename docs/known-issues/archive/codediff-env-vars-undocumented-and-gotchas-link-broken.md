# ISS — codediff's two repoindex env vars are missing from the suite's env-var list, and its link is broken

Status: resolved
Severity: doc drift
Opened: 2026-10-29
Fixed: 2026-10-29

## What broke

`AGENTS.md` says "Three environment variables exist and none is a
secret: `SGREP_RG`, `GITBRIEF_NO_CEILING`, `CODEDIFF_NO_CEILING`".
`docs/reference/REF-tool-gotchas.md` § Environment variables lists the
same three. codediff reads two more:

```
$ sgrep "environ" tools/codediff/codediff.py
tools/codediff/codediff.py:185:     env = os.environ.get("CODEDIFF_REPOINDEX")
tools/codediff/codediff.py:996:     cmd = repoindex_cmd or os.environ.get("CODEDIFF_REPOINDEX_BIN") \
```

Both appear in `codediff --help` (`--repoindex`, `--repoindex-lib`), so
they are real, supported settings. A cold agent that relies on AGENTS.md
does not know they exist.

The same gotchas section ends with
"See `docs/decision/DEC-0001-no-env-example.md` for why there is no
`.env.example`". That file does not exist. The record is
`docs/decisions/0010-no-env-example.md`, as AGENTS.md cites.

Expected: both lists name five variables, or say "three behaviour toggles
plus codediff's two repoindex locators", and the link points to
`docs/decisions/0010-no-env-example.md`.

## Why

The env-var list was written for the toggles. The repoindex locator
variables predate it or were added without updating it. The link kept a
pre-renumbering path.

## What changed

Nothing yet. Filed from the gitbrief/codediff audit (2026-10-29).

Resolved: REF-tool-gotchas and AGENTS.md now list all five variables (three toggles plus CODEDIFF_REPOINDEX / CODEDIFF_REPOINDEX_BIN) and the link points to docs/decisions/0010-no-env-example.md; docs only, codediff v0.6.9 unchanged.
