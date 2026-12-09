# ISS-0002 — `--sweep` reported this repo as already migrated

Status: fixed
Opened: unknown
Fixed: 2026-09-11

(Written 2026-12-09 from the STATUS.md bullet, per DEC-0028.)

## What broke

CFS-SPEC's `--sweep` reported this repo as already migrated, because `AGENTS.md`
had a routing table. It did not have the gates, and the 98-line `CLAUDE.md` was
still being loaded.

## Why

The sweep treated a routing table as proof of adoption. Fixed upstream in
CFS-SPEC DEC-0011.

## What changed

Upstream: CFS-SPEC DEC-0011. In this repo the half-adoption was closed by 309197d
(2026-09-11).
