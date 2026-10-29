#!/usr/bin/env python3
"""Rank where session tokens go, from Claude Code transcripts.

    python scripts/token_audit.py [--since YYYY-MM-DD] [REPORT_FILE]

Reads every ~/.claude/projects/*/*.jsonl and prints the cost split (prefix,
context re-reads, cache misses, output, guard denials) plus the heaviest
context items. Re-run after a change to see whether it paid off; the result
summary lives in docs/reference/REF-token-cost-map.md.

Cost unit: input-token equivalents (ITE). Weights: input 1, cache write 5m
1.25, cache write 1h 2.0, cache read 0.1, output 5. API usage counts are
exact; content sizes are chars/3.7 and undercount (see the calibration line).
--since keeps only sessions whose first timestamped record is on or after
that UTC date, to measure a change from the day it shipped.
Stdlib only. Output names session-id prefixes - keep it out of the repo.
"""
import collections
import glob
import json
import os
import re
import statistics
import sys
import time
from datetime import datetime

ROOT = os.path.expanduser("~/.claude/projects")
W_IN, W_CW5, W_CW1H, W_CR, W_OUT = 1.0, 1.25, 2.0, 0.1, 5.0
CPT = 3.7
IMG_TOK = 1500
ARGS = sys.argv[1:]
if any(a in ("-h", "--help") for a in ARGS):
    print(__doc__.strip())
    sys.exit(0)
SINCE = None
if "--since" in ARGS:
    i = ARGS.index("--since")
    try:
        SINCE = ARGS[i + 1]
        datetime.strptime(SINCE, "%Y-%m-%d")
    except (IndexError, ValueError):
        sys.exit("--since needs a date, YYYY-MM-DD")
    del ARGS[i:i + 2]
OUT = ARGS[0] if ARGS else None


def session_start(path):
    """First record timestamp (ISO, UTC) of a transcript, or "" if none."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            m = re.search(r'"timestamp"\s*:\s*"([^"]+)"', line)
            if m:
                return m.group(1)
    return ""

SUITE = {"xread", "sgrep", "structo", "gitbrief", "codediff", "runlite", "repomap", "tokq", "repoindex"}
RAW = {"cat", "grep", "rg", "get-content", "gc", "select-string", "sls", "head", "tail", "sed", "awk",
       "git diff", "git log", "git show", "find", "ls", "dir", "get-childitem", "type"}

PREFIX_RE = re.compile(
    r'^\s*(?:(?:cd|Set-Location|pushd)\s+(?:"[^"]*"|\'[^\']*\'|\S+)\s*(?:&&|;)\s*'
    r'|[A-Za-z_]\w*=(?:"[^"]*"|\'[^\']*\'|\S*)\s+'
    r'|\$env:\w+\s*=\s*(?:"[^"]*"|\'[^\']*\'|\S+)\s*;\s*)+')


def classify_cmd(cmd):
    c = PREFIX_RE.sub("", cmd or "").strip()
    if c.startswith("& "):
        c = c[2:].strip()
    m = re.match(r'("[^"]+"|\'[^\']+\'|\S+)', c)
    if not m:
        return "<empty>"
    w = re.split(r"[\\/]", m.group(1).strip("\"'"))[-1].lower()
    w = re.sub(r"\.(exe|cmd|bat|ps1|py)$", "", w)
    rest = c[m.end():].split()
    if w == "git":
        i = 0
        while i < len(rest) and rest[i].startswith("-"):
            i += 2 if rest[i] in ("-C", "-c") else 1
        return "git " + rest[i] if i < len(rest) else "git"
    if w in ("python", "python3", "py"):
        for j, t in enumerate(rest):
            if t == "-m" and j + 1 < len(rest):
                return "python -m " + rest[j + 1]
            if t == "-c":
                return "python -c"
            if not t.startswith("-"):
                name = re.split(r"[\\/]", t.strip("\"'"))[-1]
                tool = re.sub(r"\.py$", "", name)
                return tool if tool in SUITE else "python <script>"
        return "python"
    return w


def size_of(c):
    if c is None:
        return 0.0
    if isinstance(c, str):
        return len(c) / CPT
    n, imgs = 0, 0
    if isinstance(c, list):
        for b in c:
            if isinstance(b, dict):
                t = b.get("type")
                if t == "text":
                    n += len(b.get("text", ""))
                elif t == "image":
                    imgs += 1
                elif t == "tool_reference":
                    n += 40
                else:
                    n += len(json.dumps(b))
            else:
                n += len(str(b))
    return n / CPT + imgs * IMG_TOK


def call_cost(u):
    return (u["inp"] * W_IN + u["cw5"] * W_CW5 + u["cw1h"] * W_CW1H
            + u["cr"] * W_CR + u["out"] * W_OUT)


def tool_key(name, inp):
    if name in ("Bash", "PowerShell"):
        return name + ":" + classify_cmd((inp or {}).get("command", ""))
    if name.startswith("mcp__"):
        parts = name.split("__")
        srv = parts[1] if len(parts) > 1 else "?"
        if re.fullmatch(r"[0-9a-f-]{36}", srv):
            srv = "connector-" + srv[:4]
        return "mcp:" + srv + "/" + (parts[2] if len(parts) > 2 else "?")
    return name


# ---------------------------------------------------------------- aggregates
G = collections.defaultdict(float)
by_key = collections.defaultdict(lambda: [0, 0.0, 0.0, 0.0])   # count, raw tok, weighted ITE, max
big = []                                                       # (weighted, tok, key, session-short)
attach = collections.defaultdict(lambda: [0, 0.0, 0.0])
denial_kinds = collections.Counter()
denial_msgs = collections.Counter()
denial_waste = 0.0
denial_calls = 0
effort = collections.defaultdict(lambda: [0, 0, 0])           # calls, out, thinking
month_prefix = collections.defaultdict(list)
sess_calls = []
sess_final_ctx = []
cr_by_ctx_band = collections.Counter()
origin_kinds = collections.Counter()
clear_all = [0, 0.0]          # boundaries, net ITE saved
clear_safe = [0, 0.0]
cost_usd = 0.0
use_counts = collections.Counter()
write_vs_edit = collections.defaultdict(lambda: [0, 0.0])
sessions = 0
seen_req = set()
prefix_agg = collections.defaultdict(lambda: [0, 0.0, 0.0])    # sessions, tok, weighted
by_entry = collections.defaultdict(list)
miss_why = collections.defaultdict(lambda: [0, 0.0])

for f in sorted(glob.glob(os.path.join(ROOT, "*", "*.jsonl"))):
    if SINCE and session_start(f)[:10] < SINCE:
        continue
    sid = os.path.basename(f)[:8]
    calls = []                 # main-chain usage dicts, in order
    req_pos = {}
    items = []                 # (pos, key, tok, is_attach)
    compactions = []
    tool_uses = {}
    humans = []                # (pos, tok, after_commit, offered)
    commit_since_human = False
    last_text = ""
    denial_pos = set()
    sess_usd = 0.0
    prefix_parts = collections.defaultdict(float)
    entry = ""

    with open(f, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except Exception:
                continue
            t = r.get("type")
            if t == "cost-state" or r.get("totalCostUSD"):
                try:
                    sess_usd = max(sess_usd, float(r.get("totalCostUSD") or 0))
                except (TypeError, ValueError):
                    pass
            if t == "system" and r.get("subtype") == "compact_boundary":
                compactions.append(len(calls))
                continue
            side = bool(r.get("isSidechain"))
            m = r.get("message") if isinstance(r.get("message"), dict) else {}

            if t == "assistant":
                rid = r.get("requestId") or m.get("id")
                u = m.get("usage") or {}
                cc = u.get("cache_creation") or {}
                rec = {
                    "inp": u.get("input_tokens") or 0,
                    "cr": u.get("cache_read_input_tokens") or 0,
                    "cw5": cc.get("ephemeral_5m_input_tokens") or 0,
                    "cw1h": cc.get("ephemeral_1h_input_tokens") or 0,
                    "out": u.get("output_tokens") or 0,
                    "think": (u.get("output_tokens_details") or {}).get("thinking_tokens") or 0,
                }
                if not cc and u.get("cache_creation_input_tokens"):
                    rec["cw5"] = u["cache_creation_input_tokens"]
                rec["ctx"] = rec["inp"] + rec["cr"] + rec["cw5"] + rec["cw1h"]
                rec["ts"] = r.get("timestamp") or ""
                rec["model"] = m.get("model") or ""
                if rid not in seen_req:
                    seen_req.add(rid)
                    G["calls"] += 1
                    G["side_calls"] += side
                    for k in ("inp", "cr", "cw5", "cw1h", "out", "think"):
                        G[k] += rec[k]
                    e = effort[r.get("effort") or "?"]
                    e[0] += 1
                    e[1] += rec["out"]
                    e[2] += rec["think"]
                    if not side:
                        req_pos[rid] = len(calls)
                        calls.append(rec)
                        ctx = rec["ctx"]
                        band = "<50k" if ctx < 50e3 else "50-100k" if ctx < 100e3 else "100-200k" if ctx < 200e3 else ">200k"
                        cr_by_ctx_band[band] += rec["cr"]
                elif not side and rid in req_pos:
                    prev = calls[req_pos[rid]]
                    for k in ("out", "think"):
                        if rec[k] > prev[k]:
                            G[k] += rec[k] - prev[k]
                            prev[k] = rec[k]
                if side:
                    continue
                pos = req_pos.get(rid, len(calls))
                for b in m.get("content") or []:
                    if not isinstance(b, dict):
                        continue
                    bt = b.get("type")
                    if bt == "text":
                        last_text = b.get("text", "")
                        items.append((pos + 1, "assistant text", len(last_text) / CPT, False))
                    elif bt == "tool_use":
                        name = b.get("name", "?")
                        inp = b.get("input") or {}
                        key = tool_key(name, inp)
                        tool_uses[b.get("id")] = key
                        use_counts[key] += 1
                        itok = len(json.dumps(inp)) / CPT
                        items.append((pos + 1, "input:" + name, itok, False))
                        if name in ("Write", "Edit", "MultiEdit"):
                            write_vs_edit[name][0] += 1
                            write_vs_edit[name][1] += itok
                        if name in ("Bash", "PowerShell") and re.search(
                                r"\bgit\b[^|;&\n]*\bcommit\b", inp.get("command", "")):
                            commit_since_human = True

            elif t == "user" and not side:
                c = m.get("content")
                pos = len(calls)
                if r.get("toolDenialKind"):
                    kind = r["toolDenialKind"]
                    denial_kinds[kind] += 1
                    if kind == "permission-rule":
                        denial_pos.add(pos)
                        txt = c[0].get("content") if isinstance(c, list) and c and isinstance(c[0], dict) else ""
                        if isinstance(txt, list):
                            txt = " ".join(x.get("text", "") for x in txt if isinstance(x, dict))
                        txt = re.sub(r"^PreToolUse:\w+ hook error:\s*", "", str(txt))
                        denial_msgs[txt[:48]] += 1
                if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c):
                    for b in c:
                        if isinstance(b, dict) and b.get("type") == "tool_result":
                            key = tool_uses.get(b.get("tool_use_id"), "?")
                            items.append((pos, key, size_of(b.get("content")), False))
                elif not r.get("isMeta"):
                    o = (r.get("origin") or {}).get("kind") or r.get("turnOrigin") or "?"
                    origin_kinds[o] += 1
                    if o == "human":
                        ptok = size_of(c)
                        items.append((pos, "user prompt", ptok, False))
                        offered = "?" in last_text[-400:]
                        humans.append((pos, ptok, commit_since_human, offered))
                        commit_since_human = False

            elif t == "attachment" and not side:
                a = r.get("attachment") or {}
                at = str(a.get("type"))
                if at == "prompt_snapshot":
                    if a.get("tools") and not prefix_parts.get("_snap"):
                        prefix_parts["_snap"] = 1
                        prefix_parts["system prompt"] += len(json.dumps(a.get("systemPrompt"))) / CPT
                        for x in a["tools"]:
                            nm = x.get("name", "?")
                            g = nm.split("__")[1] if nm.startswith("mcp__") else nm
                            if re.fullmatch(r"[0-9a-f-]{36}", g):
                                g = "connector-" + g[:4]
                            prefix_parts["tool:" + g] += len(json.dumps(x)) / CPT
                    continue
                if not entry:
                    entry = r.get("entrypoint") or ""
                if len(calls) == 0:
                    prefix_parts["attach:" + at] += len(json.dumps(a)) / CPT
                else:
                    items.append((len(calls), "attach:" + at, len(json.dumps(a)) / CPT, True))
            if not entry and r.get("entrypoint"):
                entry = r["entrypoint"]

    if not calls:
        continue
    sessions += 1
    cost_usd += sess_usd
    n = len(calls)
    sess_calls.append(n)
    sess_final_ctx.append(calls[-1]["ctx"])
    fixed = calls[0]["ctx"]
    month_prefix[time.strftime("%Y-%m", time.localtime(os.path.getmtime(f)))].append(fixed)
    G["fixed_cr"] += fixed * n * W_CR + fixed * W_CW1H
    by_entry[entry or "?"].append(fixed)
    if not compactions and n > 1:
        G["cal_growth"] += calls[-1]["ctx"] - fixed
        G["cal_items"] += sum(tok for p, k, tok, a in items if 1 <= p <= n - 1)
        G["cal_think"] += sum(c["think"] for c in calls[:-1])
        G["cal_cw"] += sum(c["cw5"] + c["cw1h"] for c in calls[1:])
    for i, c in enumerate(calls[1:], 1):
        cw = c["cw5"] + c["cw1h"]
        if c["ctx"] > 30e3 and cw > 0.5 * c["ctx"]:
            try:
                gap = (datetime.fromisoformat(c["ts"].replace("Z", "+00:00"))
                       - datetime.fromisoformat(calls[i - 1]["ts"].replace("Z", "+00:00"))).total_seconds() / 60
            except ValueError:
                gap = -1
            why = ("model switch" if c["model"] != calls[i - 1]["model"]
                   else "idle >60m" if gap > 60 else "idle 5-60m" if gap > 5 else "prefix change <5m")
            miss_why[why][0] += 1
            miss_why[why][1] += c["cw5"] * W_CW5 + c["cw1h"] * W_CW1H
            G["miss_n"] += 1
            G["miss_tok"] += cw
            G["miss_cost"] += c["cw5"] * W_CW5 + c["cw1h"] * W_CW1H
    if prefix_parts.pop("_snap", None):
        G["snap_sessions"] += 1
        for part, tok in prefix_parts.items():
            pa = prefix_agg[part]
            pa[0] += 1
            pa[1] += tok
            pa[2] += tok * (W_CW1H + W_CR * (n - 1))

    def remaining(p):
        end = n
        for cpos in compactions:
            if cpos >= p:
                end = min(end, cpos)
                break
        return max(0, end - p)

    for p, key, tok, is_att in items:
        if p > n:
            continue
        rem = remaining(p)
        w = tok * (W_CW1H + W_CR * max(0, rem - 1)) if rem else 0.0
        if is_att:
            a = attach[key]
            a[0] += 1
            a[1] += tok
            a[2] += w
        else:
            s = by_key[key]
            s[0] += 1
            s[1] += tok
            s[2] += w
            s[3] = max(s[3], tok)
            if not key.startswith(("input:", "assistant", "user")):
                big.append((w, tok, key, sid))
        G["items_w"] += w

    for p in denial_pos:
        if p < n:
            denial_waste += call_cost(calls[p])
            denial_calls += 1

    # clear-rule savings: at a human prompt that follows a committed task
    for which, safe in ((clear_all, False), (clear_safe, True)):
        carried, last_p = 0.0, None
        bounds = [(p, ptok) for p, ptok, ac, off in humans if ac and (not safe or not off) and p < n]
        for i, (p, ptok) in enumerate(bounds):
            nxt = bounds[i + 1][0] if i + 1 < len(bounds) else n
            for cpos in compactions:
                if p <= cpos < nxt:
                    nxt = cpos
            carried = max(0.0, calls[p]["ctx"] - fixed - ptok)
            saved = carried * W_CR * (nxt - p) - fixed * W_CW1H
            which[0] += 1
            which[1] += saved

# ---------------------------------------------------------------- report
total = G["inp"] * W_IN + G["cw5"] * W_CW5 + G["cw1h"] * W_CW1H + G["cr"] * W_CR + G["out"] * W_OUT
L = []
P = L.append
P(f"sessions {sessions}  api calls {int(G['calls'])} (sidechain {int(G['side_calls'])})  api-equiv cost ${cost_usd:,.0f}")
P(f"TOTAL {total/1e6:,.1f}M ITE")
for k, w, lab in (("inp", W_IN, "uncached input"), ("cw5", W_CW5, "cache write 5m"), ("cw1h", W_CW1H, "cache write 1h"),
                  ("cr", W_CR, "cache read"), ("out", W_OUT, "output (all)")):
    P(f"  {lab:16} {G[k]/1e6:9.1f}M tok  {G[k]*w/1e6:8.1f}M ITE  {100*G[k]*w/total:5.1f}%")
P(f"  of output, thinking {G['think']/1e6:.1f}M tok = {100*G['think']/max(1,G['out']):.0f}% of output tokens, {100*G['think']*W_OUT/total:.1f}% of total")
P(f"fixed prefix (first-call ctx) median {statistics.median(month_prefix[max(month_prefix)] if month_prefix else [0]):,.0f} latest month")
for mo in sorted(month_prefix):
    v = month_prefix[mo]
    P(f"  {mo}: sessions {len(v):3}  median {statistics.median(v):8,.0f}  p90 {sorted(v)[int(.9*(len(v)-1))]:8,.0f}")
P(f"  fixed-prefix share of total ~{100*G['fixed_cr']/total:.1f}%  ({G['fixed_cr']/1e6:.1f}M ITE)")
for e, v in sorted(by_entry.items(), key=lambda x: -len(x[1])):
    P(f"  entrypoint {e:16} sessions {len(v):3}  median prefix {statistics.median(v):8,.0f}")
P(f"prefix composition ({int(G['snap_sessions'])} sessions with a snapshot): sessions  mean-tok  weighted  share-of-total")
for part, (c, tk, w) in sorted(prefix_agg.items(), key=lambda x: -x[1][2])[:22]:
    P(f"  {part:36.36} {c:4} {tk/c:8,.0f} {w/1e6:7.2f}M {100*w/total:5.1f}%")
P(f"context items after the first call (tool results, prompts, inputs, attachments) weighted {G['items_w']/1e6:.1f}M ITE = {100*G['items_w']/total:.1f}%")
P(f"calibration (no-compaction sessions): ctx growth {G['cal_growth']/1e6:.1f}M vs estimated items {G['cal_items']/1e6:.1f}M"
  f" (ratio {G['cal_growth']/max(1,G['cal_items']):.2f}); thinking emitted {G['cal_think']/1e6:.1f}M; cache-written after call 1 {G['cal_cw']/1e6:.1f}M")
P(f"full re-cache events (cw > half of ctx after call 1): {int(G['miss_n'])}  {G['miss_tok']/1e6:.1f}M tok  {G['miss_cost']/1e6:.1f}M ITE ({100*G['miss_cost']/total:.1f}%)")
P("  by cause: " + ", ".join(f"{k} {v[0]} ({v[1]/1e6:.1f}M ITE)" for k, v in sorted(miss_why.items(), key=lambda x: -x[1][1])))
P(f"calls/session median {statistics.median(sess_calls):.0f} p90 {sorted(sess_calls)[int(.9*(len(sess_calls)-1))]} max {max(sess_calls)}")
P(f"final ctx median {statistics.median(sess_final_ctx):,.0f} p90 {sorted(sess_final_ctx)[int(.9*(len(sess_final_ctx)-1))]:,.0f}")
crt = sum(cr_by_ctx_band.values()) or 1
P("cache-read by context band: " + "  ".join(f"{b} {100*cr_by_ctx_band[b]/crt:.0f}%" for b in ("<50k", "50-100k", "100-200k", ">200k")))
P("")
P("effort: calls  out-tok/call  thinking-share")
for k, (c, o, th) in sorted(effort.items(), key=lambda x: -x[1][0]):
    P(f"  {k:8} {c:6}  {o/max(1,c):7.0f}  {100*th/max(1,o):4.0f}%")
P("")
P(f"guard denials {denial_kinds['permission-rule']}  ->{denial_calls} extra round trips, ~{denial_waste/1e6:.2f}M ITE ({100*denial_waste/total:.1f}%)")
P("  denial kinds: " + ", ".join(f"{k} {v}" for k, v in denial_kinds.most_common()))
for k, v in denial_msgs.most_common(10):
    P(f"  {v:4}  {k}")
P("")
P(f"clear-after-committed-task: {clear_all[0]} boundaries, net {clear_all[1]/1e6:.1f}M ITE ({100*clear_all[1]/total:.1f}%) upper bound")
P(f"  excluding boundaries where last reply asked/offered: {clear_safe[0]} boundaries, net {clear_safe[1]/1e6:.1f}M ITE ({100*clear_safe[1]/total:.1f}%)")
P("  human-turn origins: " + ", ".join(f"{k} {v}" for k, v in origin_kinds.most_common()))
P("")
P("context items by key (weighted ITE): count  raw-tok  weighted  max")
for k, (c, tk, w, mx) in sorted(by_key.items(), key=lambda x: -x[1][2])[:45]:
    P(f"  {k:42.42} {c:6} {tk/1e3:8.0f}k {w/1e6:7.2f}M {mx:8.0f}")
P("")
P("attachments: count raw-tok weighted")
for k, (c, tk, w) in sorted(attach.items(), key=lambda x: -x[1][2])[:15]:
    P(f"  {k:42.42} {c:6} {tk/1e3:8.0f}k {w/1e6:7.2f}M")
P("")
P("Write vs Edit inputs: " + ", ".join(f"{k} {c} calls {t/1e3:.0f}k tok ({t/max(1,c):.0f}/call)" for k, (c, t) in write_vs_edit.items()))
P("")
suite_n = sum(v for k, v in use_counts.items() if k.split(":")[-1] in SUITE)
raw_n = sum(v for k, v in use_counts.items() if k.split(":")[-1] in RAW)
P(f"suite calls {suite_n}  raw-equivalent shell calls {raw_n}  Read {use_counts['Read']}  Grep {use_counts['Grep']}  Glob {use_counts['Glob']}")
P("")
P("top 25 single results by weighted cost: weighted tok key session")
for w, tk, key, s in sorted(big, reverse=True)[:25]:
    P(f"  {w/1e3:8.0f}k {tk:8.0f}  {key:40.40} {s}")

if OUT:
    with open(OUT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(L) + "\n")
print("\n".join(L))
