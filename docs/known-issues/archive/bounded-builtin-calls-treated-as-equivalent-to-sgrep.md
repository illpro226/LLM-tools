# agent treats a guard-hook-*allowed* bounded Grep/Read call as equivalent to using sgrep/xread, when the output shape is still worse

**FIXED 2026-10-28 (guard hook, no code change).** The close condition is
met, so the nudge stays and the escalation (a line-count deny) is not added.
From 2026-09-28 to 2026-10-27 the hook logged 12 `nudge_sent` rows. **8 of
the 12 nudged sessions called `sgrep` afterwards** (in `events.jsonl`,
same session id). By model:

| model | nudged | sgrep after | any suite tool after | carve-out passes after |
|---|---|---|---|---|
| claude-opus-5-5 | 8 | 7 | 8 | 35 |
| claude-sonnet-5-5 | 2 | 1 | 1 | 0 |
| claude-opus-4-8 | 2 | 0 | 1 | 7 |

Four of the eight came from sessions that had used sgrep before the nudge,
so the cleaner test is the other eight, which had no sgrep before it. Four
of those switched, and each switch came 0–20 seconds after the nudge
(e311a54f, c7b511a1, fcc97f48 on Opus 5.5; ca9f5097 on Sonnet 5.5). That
timing points to the nudge as the cause. The comparison group is sessions
with carve-out passes that never got a nudge. Of those under a Claude 5
model, 0 of 4 used sgrep, which matches the 0 of 9 recorded before the
nudge shipped.

Residuals, recorded but not acted on:
- Opus 4.8 ignored the nudge in both of its sessions. That model is no
  longer the default, so its result does not justify a deny.
- The nudge changes which tool comes next, but it does not stop the
  narrowed Grep calls. 42 carve-out passes came after a nudge, 25 of them
  in one Opus 5.5 session (e63ffade) that never switched. If that pattern
  becomes common, the escalation is still the one named below: deny
  content-mode Grep above a line count. The `head_limit` values seen on
  passes are mostly 20–25, with a tail up to 200.

Method: a throwaway script, not kept in the repo, joined
`.savings/carveout-passes.jsonl` to `.savings/events.jsonl` on the session
id. For each nudge it compared timestamps before and after.

**MITIGATED 2026-09-24 (guard hook).** The log answered the question below.
From 2026-09-14 to 2026-09-21, `.savings/carveout-passes.jsonl` recorded 9
carve-out passes under `claude-opus-5` (5x `head_limit`) and `claude-sonnet-5`
(4x `single_file`). None of those sessions called `sgrep` afterwards, and the
Sonnet session called no suite tool at all. So the behavior still happens
under the current models, and the nudge went in: `nudge_grep` in PostToolUse,
sent at most once per session, only when a content-mode Grep returned 8 or
more lines. It names what sgrep does differently (collapse, rank, cap), not
just that sgrep exists. The PostToolUse matcher now includes `Grep`, in the
installers and in the live settings. Tests are in `scripts/test-guard-hook.py`.
Each nudge logs a `kind: "nudge_sent"` row to the same jsonl. **Close this**
once those rows are regularly followed by an `sgrep` event in
`.savings/events.jsonl` for the same session. If they aren't, the nudge alone
doesn't fix it, and the next step is to deny above a line count instead.

**STATUS at filing: open.** **Update 2026-09-11: still open; instrumented,
not yet fixed.** The recommended nudge was deliberately *not* added yet. This
issue's diagnosis rests on the agent's judgment being unreliable under task
pressure - a claim measured under one model. Adding a permanent per-session
nudge to fix a behavior that may no longer reproduce is the same mistake
docs/decisions/0009 made in the other direction (see the memory note
`adoption-is-model-dependent`). So the guard hook now *logs* every Grep call
the carve-out lets through - `.savings/carveout-passes.jsonl`, with kind
(`head_limit` / `single_file`), session id and model - and savings events
carry a session id, so a carve-out pass can be correlated with whether an
`sgrep` call followed in the same session. Silent: no deny, no message, so
the logging does not itself alter the behavior being measured. Read that log
before adding the nudge; if narrowed-Grep-instead-of-sgrep no longer appears
under the current model, close this instead of fixing it.

- **What broke:** during the same 2026-08-23 session covered in
  [`guard-hook-python-m-json-tool-bypasses-structo-redirect.md`](guard-hook-python-m-json-tool-bypasses-structo-redirect.md),
  the agent hit several guard-hook denials on directory-wide `Grep`-tool
  calls ("Grep in content mode across a directory dumps raw lines. Use
  sgrep..."). Each time, instead of switching to `sgrep`, the agent
  narrowed the *same* `Grep` call — single file, or `head_limit` under the
  hook's threshold — which the hook then allowed. When later asked why it
  hadn't used `sgrep`/`xread` at all that session, the agent's first answer
  was that this was fine: the hook's own bounded-variant carve-out (single-
  file grep, `head_limit ≤ 25`, offset/limit Reads) meant those calls
  weren't the failure mode the hook exists to prevent. The user pushed
  back, correctly: `sgrep --help` describes it as a "ripgrep wrapper that
  condenses results into a ranked, deduplicated digest," with match
  collapsing and a token cap (`--max-tokens`, default 1500) *on by
  default, independent of query size*. A single-file `Grep` call still
  returns one raw line per match with no collapsing or ranking — smaller
  in absolute bytes than an unbounded directory dump, but not the leaner
  output shape `sgrep` exists to produce. The agent had conflated "the
  hook didn't block this" with "this was the efficient choice," which
  are different claims — the carve-out exists for latency/ergonomics on
  genuinely small, precise lookups, not as a signal that `sgrep` would add
  nothing.
- **When it happens:** any bounded/single-file search or read that the
  guard hook's carve-out permits without redirecting. These are exactly
  the calls that never produce a denial message, so there's no prompt-time
  moment that raises the question "would the suite tool still have been
  better here?" — the absence of friction reads as an absence of an
  available choice.
- **Why it happened (best available explanation):** the guard hook's deny
  messages are the *only* mechanism that reliably changes tool choice
  (per the resolved `agent-defaults-to-builtins-mid-task` finding). A
  carve-out, by construction, produces silence instead of a redirect
  message — so for the class of calls it exempts, the mechanism that
  works has nothing to act on, and the agent's own judgment (which that
  same resolved issue found unreliable under task pressure) is what's left
  running the decision.
- **What actually worked, for comparison:** none in this session — this
  pattern wasn't caught by the agent itself, only by the user reading
  `sgrep --help` and comparing it against what the agent had actually
  called.
- **Recommended fix:** the existing PostToolUse "once-per-session nudge on
  allowed mid-size whole-file Reads" (from the resolved
  `agent-defaults-to-builtins-mid-task` fix) is the right shape of
  mechanism for this too — extend an equivalent nudge to `Grep`-tool calls
  that pass the carve-out (single-file content mode, or `head_limit`
  under threshold) pointing at `sgrep`'s collapsing/ranking behavior
  specifically, not just its existence, since "you could have used sgrep"
  is weaker than "sgrep would have deduplicated and ranked these matches
  instead of returning every raw line." Once-per-session keeps it from
  being spam on legitimately trivial one-off lookups where the difference
  is negligible.
