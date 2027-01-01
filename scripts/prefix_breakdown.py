#!/usr/bin/env python3
"""Break down one session's fixed prefix - what its first API call carried.

    python scripts/prefix_breakdown.py [SESSION ...]

SESSION is a transcript path or a session-id prefix; with none, the newest
transcript under ~/.claude/projects. Prints the exact first-call context (from
API usage) and estimated part sizes (chars/3.7, which tracks the exact total
within ~2% for the prefix): system prompt, each tool schema, each attachment,
then the deferred-tool names by MCP server and the skill listing by plugin.
Use it to check a settings change in a new session; token_audit.py gives the
cross-session view. Stdlib only.
"""
import collections
import glob
import json
import os
import re
import sys

ROOT = os.path.expanduser("~/.claude/projects")
CPT = 3.7


def resolve(arg):
    if os.path.isfile(arg):
        return arg
    hits = glob.glob(os.path.join(ROOT, "*", arg + "*.jsonl"))
    if len(hits) != 1:
        sys.exit(f"prefix_breakdown: {len(hits)} transcripts match {arg!r}")
    return hits[0]


def breakdown(path):
    parts = collections.Counter()
    deferred = collections.Counter()
    skills = collections.Counter()
    first = None
    entry = ""
    tools = 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            entry = entry or r.get("entrypoint") or ""
            if r.get("isSidechain"):
                continue
            t = r.get("type")
            if t == "assistant" and first is None:
                u = (r.get("message") or {}).get("usage") or {}
                first = sum(u.get(k) or 0 for k in
                            ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"))
                continue
            if t != "attachment":
                continue
            a = r.get("attachment") or {}
            at = str(a.get("type"))
            if at == "prompt_snapshot":
                if a.get("tools") and not tools:
                    parts["system prompt"] += len(json.dumps(a.get("systemPrompt"))) / CPT
                    for x in a["tools"]:
                        nm = x.get("name", "?")
                        parts["tool:" + (nm.split("__")[1] if nm.startswith("mcp__") else nm)] += len(json.dumps(x)) / CPT
                        tools += 1
                continue
            if first is not None:
                continue
            parts["attach:" + at] += len(json.dumps(a)) / CPT
            if at == "deferred_tools_delta":
                for s in a.get("addedLines") or a.get("addedNames") or []:
                    s = s if isinstance(s, str) else json.dumps(s)
                    deferred[s.split("__")[1] if s.startswith("mcp__") else "(built-in)"] += len(s) / CPT
            elif at == "skill_listing":
                for s in re.split(r"\n(?=- )", a.get("content") or ""):
                    m = re.match(r"- (\S+?):(?:\s|$)", s)
                    name = m.group(1) if m else "?"
                    skills[name.rsplit(":", 1)[0] if ":" in name else "(user/bundled)"] += len(s) / CPT

    sid = os.path.basename(path)[:8]
    print(f"== {sid}  {entry or '?'}  first call {first or 0:,} tokens  "
          f"({tools} tool schemas, parts sum ~{sum(parts.values()):,.0f})")
    for k, v in parts.most_common():
        if v >= 300:
            print(f"  {v:7,.0f}  {k}")
    for title, c in (("deferred-tool names by server", deferred), ("skill listing by source", skills)):
        if c:
            print(f"  -- {title}")
            for k, v in c.most_common(8):
                print(f"  {v:7,.0f}  {k}")


args = sys.argv[1:]
if not args:
    def born(p):  # creation time where the OS records it; live sessions keep bumping mtime
        st = os.stat(p)
        return getattr(st, "st_birthtime", st.st_mtime)
    newest = max(glob.glob(os.path.join(ROOT, "*", "*.jsonl")), key=born, default=None)
    if not newest:
        sys.exit("prefix_breakdown: no transcripts under " + ROOT)
    args = [newest]
for a in args:
    breakdown(resolve(a))
