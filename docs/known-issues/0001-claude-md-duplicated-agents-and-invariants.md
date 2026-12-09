# ISS-0001 — CLAUDE.md duplicated AGENTS.md and INVARIANTS.md

Status: fixed
Opened: unknown (STATUS says "for weeks" before the fix)
Fixed: 2026-09-11

(Written 2026-12-09 from the STATUS.md bullet, per DEC-0028.)

## What broke

`CLAUDE.md` had a "Suite-wide conventions" section that restated rules
`INVARIANTS.md` already held as the authority: two copies of a rule, one of them
loaded every turn.

## Why

The CFS adoption had stopped at the routing table; the 98-line `CLAUDE.md` kept
being loaded alongside `AGENTS.md`.

## What changed

Removed rather than merged, in 309197d ("Finish the adoption that stopped at the
routing table", 2026-09-11).
