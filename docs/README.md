# Repository Documentation

LLM-tools is a toolkit of small CLI utilities that help coding agents spend fewer tokens. Nine tools are live, two are archived (`docs/decisions/0009`); [`START.md`](../START.md) is the original per-tool spec and bootstrap-prompt reference.

## Current Layout

- `tools/<name>/`: one directory per tool
- `docs/`: repository documentation
- `docs/decisions/`: architecture and scope decisions
- `docs/PRDs/`: product requirement drafts and tool briefs
- `docs/known-issues/`: open limitations, bugs, and follow-ups
- Each `tools/<name>/` directory also carries a standard tool-level doc set:
  `README.md`, `PRD.md`, `ARCHITECTURE.md`, `STATUS.md`, `ROADMAP.md`,
  `CHANGELOG.md`, `DECISIONS.md`, and `TESTING.md`.

## Working Rules

- Keep CLI output plain text, deterministic, and citable
- Prefer Python or Go for implementations
- Support `--max-tokens N` or `--max-bytes` where output can grow large
- Add fixture-based tests for parsing, ranking, and fallback behavior

## Where To Start

1. Read [`START.md`](../START.md) for the tool list and shared conventions.
2. Read [`AGENTS.md`](../AGENTS.md) for contributor guidance.
3. Create new work under `tools/<name>/` and document tool-specific behavior alongside the code.
