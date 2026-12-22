# REF — the test suite

Moved out of `AGENTS.md` (line cap, 2026-12-09), unchanged.

`test_all.py` runs all nine suites plus `mcp/`, `conformance/` (code copied
between tools must agree, `docs/decisions/0012`) and `hook`
(`scripts/test-guard-hook.py` on `hooks/llm-tools-guard.py`; `--hook PATH`
tests another copy). `--archived` adds rq/testmap. One tool:
`cd tools/<name>` then `python -m pytest`; archived ones from `archive/<name>/`. `--help`
carries the current flags, so they are not restated anywhere.

- Seven environment variables exist and none is a secret — listed in
  `docs/reference/REF-tool-gotchas.md`. **Nothing loads a `.env`** and
  there is deliberately no `.env.example` — see `docs/decisions/0010`.
