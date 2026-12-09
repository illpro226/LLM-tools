# REF — the test suite

Moved out of `AGENTS.md` (line cap, 2026-12-09), unchanged.

`test_all.py` runs all nine suites plus `mcp/` and `conformance/` (code copied
between tools must agree, `docs/decisions/0012`; `--archived` adds rq/testmap). One tool:
`cd tools/<name>` then `python -m pytest`; archived ones from `archive/<name>/`. `--help`
carries the current flags, so they are not restated anywhere.

- Five environment variables exist and none is a secret: three toggles
  (`SGREP_RG`, `GITBRIEF_NO_CEILING`, `CODEDIFF_NO_CEILING`) and codediff's
  repoindex locators (`CODEDIFF_REPOINDEX`, `CODEDIFF_REPOINDEX_BIN`) — see
  `docs/reference/REF-tool-gotchas.md`. **Nothing loads a `.env`** and
  there is deliberately no `.env.example` — see `docs/decisions/0010`.
