#!/usr/bin/env python3
"""Fail when STATUS.md has stopped telling the truth.

STATUS.md is the file that rots fastest, and a rotted one is worse than a
missing one because it is trusted. This is the check that can return "no".

    python scripts/check_status.py [root] [--strict] [--path DIR ...]

Default mode (CI, test suites): structure, placeholders, and committed
staleness - a code commit newer than the last commit that touched STATUS.md
is a failure. Commits are compared, not dates: a same-day commit counts, and
editing the date without committing STATUS.md clears nothing. The date must
also not predate the last code commit. With no committed STATUS.md to compare
against, the date is all that is checked, and a note says so.

Code paths, first match wins: --path; a `status-paths:` line in AGENTS.md
(outside the Commands fence); otherwise every top-level directory and file
except docs, dot-entries and prose (*.md, LICENSE...).

--strict (pre-commit hooks): also requires STATUS.md to be part of the
current diff whenever a code path is dirty. Updating STATUS.md is part of
the change, not follow-up.

Stdlib only. Exit 0 clean, 1 on any finding.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import re
import subprocess
import sys
from pathlib import Path

PLACEHOLDER_RE = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
DATE_RE = re.compile(r"^Last updated:\s*(\d{4})-(\d{2})-(\d{2})\s*$", re.MULTILINE)
HEADING_RE = re.compile(r"^#{1,6}\s+(.*?)\s*$")

# Normalized heading text -> the question that section answers. All required:
# a STATUS.md that cannot say "broken" is decoration.
REQUIRED_SECTIONS = {
    "works": "what is true",
    "broken / stale": "what is false",
    "next": "what is unfinished",
}
SECTION_ALIASES = {"broken/stale": "broken / stale"}

# Not code: documentation, prose files at the root, and dot-entries (.git,
# .claude, .github, .env.example). Everything else at the top level is watched,
# because the layout is the stack's to choose (SPEC: contract is required,
# code layout is not) and a fixed src/tests/scripts/ops list was blind to
# backend/ or app/.
NON_CODE_DIRS = {"docs", "doc"}
NON_CODE_SUFFIXES = {".md", ".markdown", ".txt", ".rst", ".adoc"}
NON_CODE_PREFIXES = ("license", "licence", "copying", "notice", "authors")
# The project's own copies of the CFS gates. Updating them changes no project
# behaviour, so a commit that touches only these is not a reason for STATUS.md
# to change - the 2026-11-21 rollout made every updated project read stale.
# A commit touching these and real code still counts, through the code. In a
# tool repo the gates under template/ are the product and stay watched.
GATE_FILES = ("scripts/check_status.py", "scripts/check_env.py")
GATE_EXCLUDES = [f":(exclude){g}" for g in GATE_FILES]
STATUS_PATHS_RE = re.compile(r"^status-paths:[ \t]*(.*?)[ \t]*$",
                             re.MULTILINE | re.IGNORECASE)


def normalize(heading: str) -> str:
    key = " ".join(heading.lower().split())
    return SECTION_ALIASES.get(key, key)


def sections(body: str) -> dict[str, list[str]]:
    """Map normalized heading -> its body lines, comments and blanks dropped."""
    found: dict[str, list[str]] = {}
    current: str | None = None
    for line in body.splitlines():
        m = HEADING_RE.match(line)
        if m:
            current = normalize(m.group(1))
            found.setdefault(current, [])
            continue
        if current is None:
            continue
        text = line.strip()
        if not text or text.startswith("<!--"):
            continue
        found[current].append(text)
    return found


# Directory spellings for the issue kind (the kind is the rule, not the name),
# and the two file spellings: ISS-0007-x.md and the unprefixed 0007-x.md.
ISSUE_DIRS = ("issue", "issues", "known-issues", "known_issues", "bugs")
ISSUE_FILE_RE = re.compile(r"^(?:ISS-)?(\d{4})(?:-.*)?\.md$")
ISSUE_REF_RE = re.compile(r"\bISS-(\d{4})\b")
BULLET_RE = re.compile(r"^[-*+]\s+(.*)$")
# An explicit "nothing known" bullet is a claim, not an unrecorded problem.
NOTHING_RE = re.compile(r"^\W*(nothing|none|no known|no open|no issues)\b", re.IGNORECASE)


def issue_numbers(root: Path) -> set[int]:
    """Numbers of every issue record the project has, under any spelling."""
    found: set[int] = set()
    for alias in ISSUE_DIRS:
        d = root / "docs" / alias
        if d.is_dir():
            for f in d.iterdir():
                m = ISSUE_FILE_RE.match(f.name)
                if f.is_file() and m:
                    found.add(int(m.group(1)))
    return found


def broken_bullets(body: str) -> list[tuple[int, str]]:
    """(line number, text) of each top-level bullet in `Broken / stale`; the
    text includes its indented continuation lines."""
    out: list[tuple[int, str]] = []
    in_section = False
    for n, line in enumerate(body.splitlines(), 1):
        h = HEADING_RE.match(line)
        if h:
            in_section = normalize(h.group(1)) == "broken / stale"
            continue
        if not in_section:
            continue
        m = BULLET_RE.match(line)
        if m:
            out.append((n, m.group(1)))
        elif out and line[:1].isspace() and line.strip():
            out[-1] = (out[-1][0], out[-1][1] + " " + line.strip())
    return out


def broken_findings(root: Path, body: str) -> list[str]:
    """Every problem STATUS.md reports must have an issue record, so it gets a
    cause and a closure instead of living only in a bullet (DEC-0028)."""
    have = issue_numbers(root)
    out: list[str] = []
    for n, text in broken_bullets(body):
        refs = ISSUE_REF_RE.findall(text)
        if not refs:
            if not NOTHING_RE.match(text):
                out.append(
                    f"STATUS.md:{n} 'Broken / stale' bullet cites no issue record - "
                    f"file docs/issue/ISS-NNNN-*.md (what broke / why / what "
                    f"changed) and cite it as ISS-NNNN, or say 'nothing known'")
            continue
        for ref in refs:
            if int(ref) not in have:
                out.append(
                    f"STATUS.md:{n} cites ISS-{ref}, which has no file in docs/issue/")
    return out


def is_stale(status_date: _dt.date, last_code_change: _dt.date | None) -> bool:
    """Pure decision, kept free of git so it can be tested directly."""
    if last_code_change is None:
        return False
    return last_code_change > status_date


def _git(root: Path, *args: str) -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(root), *args],
            # utf-8 explicitly: the console code page (cp1252) cannot decode a
            # UTF-8 byte in STATUS.md, which left stdout None and crashed --all.
            capture_output=True, text=True, check=False,
            encoding="utf-8", errors="replace",
        )
    except (OSError, ValueError):
        return None
    if out.returncode != 0 or out.stdout is None:
        return None
    # Trailing newlines only. A full strip() ate the leading space of the first
    # porcelain line (" M src/app.py"), so --strict read "rc/app.py" - blind to
    # an unstaged code edit, and blind to an unstaged STATUS.md, which sorts
    # first and became "TATUS.md".
    return out.stdout.rstrip("\r\n")


def is_code_entry(name: str, is_dir: bool) -> bool:
    """Is a top-level entry code? Pure, so the rule is testable without a tree."""
    if not name or name.startswith("."):
        return False
    lower = name.lower()
    if is_dir:
        return lower not in NON_CODE_DIRS
    if lower.startswith(NON_CODE_PREFIXES):
        return False
    return Path(lower).suffix not in NON_CODE_SUFFIXES


def declared_code_paths(root: Path) -> list[str] | None:
    """The `status-paths:` override in AGENTS.md, or None when there is none."""
    agents = root / "AGENTS.md"
    if not agents.is_file():
        return None
    m = STATUS_PATHS_RE.search(agents.read_text(encoding="utf-8"))
    if not m:
        return None
    paths = [p.strip("`'\"/") for p in re.split(r"[\s,]+", m.group(1))]
    return [p for p in paths if p] or None


def detected_code_paths(root: Path) -> list[str]:
    """Top-level code entries. Tracked plus untracked-but-not-ignored files
    when git can say, so build output and node_modules stay out; the
    directory listing otherwise."""
    listed = _git(root, "ls-files", "--cached", "--others", "--exclude-standard")
    found: dict[str, bool] = {}
    if listed:
        for line in listed.splitlines():
            line = line.strip().strip('"')
            if not line:
                continue
            head, sep, _ = line.partition("/")
            found[head] = found.get(head, False) or bool(sep)
    else:
        for entry in root.iterdir():
            found[entry.name] = entry.is_dir()
    return sorted(n for n, is_dir in found.items() if is_code_entry(n, is_dir))


def code_paths(root: Path, override: list[str] | None = None) -> list[str]:
    """--path, else AGENTS.md's status-paths, else detection."""
    if override:
        return list(override)
    return declared_code_paths(root) or detected_code_paths(root)


def last_status_commit(root: Path) -> str | None:
    """The newest commit that touched STATUS.md, or None if there is none."""
    if _git(root, "rev-parse", "--git-dir") is None:
        return None
    return _git(root, "log", "-1", "--format=%H", "--", "STATUS.md") or None


def code_commits_since(root: Path, sha: str, paths: list[str]) -> list[str] | None:
    """'<short sha> <subject>' per code commit after sha, newest first, or
    None if git cannot say."""
    if not paths:
        return []
    out = _git(root, "log", "--format=%h %s", f"{sha}..HEAD", "--",
               *paths, *GATE_EXCLUDES)
    if out is None:
        return None
    return [line for line in out.splitlines() if line.strip()]


def last_code_commit_date(root: Path, paths: list[str]) -> _dt.date | None:
    """Date of the newest commit touching a code path, or None if unknowable."""
    if not paths or _git(root, "rev-parse", "--git-dir") is None:
        return None
    stamp = _git(root, "log", "-1", "--format=%cs", "--", *paths, *GATE_EXCLUDES)
    if not stamp:
        return None
    try:
        return _dt.date.fromisoformat(stamp)
    except ValueError:
        return None


def dirty_paths(root: Path) -> list[str] | None:
    """Paths under root with uncommitted changes, relative to root, or None if
    unknowable.

    Porcelain paths are relative to the repository, not to root. For a project
    nested in a larger repo they matched none of its code paths and not its
    STATUS.md, so they are re-rooted here and anything outside is dropped."""
    if _git(root, "rev-parse", "--git-dir") is None:
        return None
    prefix = _git(root, "rev-parse", "--show-prefix")
    porcelain = _git(root, "status", "--porcelain")
    if prefix is None or porcelain is None:
        return None
    out = []
    for line in porcelain.splitlines():
        if len(line) < 4:
            continue
        path = line[3:]
        if " -> " in path:  # rename: the destination is what changed
            path = path.split(" -> ", 1)[1]
        path = path.strip().strip('"')
        if path.startswith(prefix):
            out.append(path[len(prefix):])
    return out


def check(root: Path, paths: list[str] | None = None, strict: bool = False,
          notes: list[str] | None = None) -> list[str]:
    """Return one line per finding. Empty list means the file is honest.

    `paths` None resolves them: AGENTS.md's status-paths, else detection.
    `notes` collects lines that are not failures, such as a weaker check."""
    findings: list[str] = []
    if notes is None:
        notes = []
    watched = code_paths(root, paths)
    status = root / "STATUS.md"
    if not status.is_file():
        return ["STATUS.md is missing"]

    body = status.read_text(encoding="utf-8")

    for m in PLACEHOLDER_RE.finditer(body):
        findings.append(f"STATUS.md still holds an unresolved placeholder: {m.group(1)}")

    found = sections(body)
    for name, question in REQUIRED_SECTIONS.items():
        if name not in found:
            findings.append(f"STATUS.md has no '{name}' section ({question})")
        elif not found[name]:
            findings.append(
                f"STATUS.md section '{name}' is empty - say so explicitly ({question})"
            )

    findings.extend(broken_findings(root, body))

    date_match = DATE_RE.search(body)
    if not date_match:
        findings.append("STATUS.md has no parseable 'Last updated: YYYY-MM-DD' line")
        return findings

    try:
        status_date = _dt.date(*(int(g) for g in date_match.groups()))
    except ValueError:
        findings.append(f"STATUS.md 'Last updated' is not a real date: {date_match.group(0)}")
        return findings

    if status_date > _dt.date.today():
        findings.append(f"STATUS.md is dated in the future: {status_date.isoformat()}")

    shown = ", ".join(watched) or "none found"
    status_sha = last_status_commit(root)
    newer = code_commits_since(root, status_sha, watched) if status_sha else None
    if newer:
        findings.append(
            f"STATUS.md is stale: {len(newer)} code commit(s) since STATUS.md "
            f"was last committed ({status_sha[:7]}), newest: {newer[0]} "
            f"(paths: {shown})"
        )
    else:
        # The date is checked too: commits alone passed a STATUS.md committed
        # after the code with its `Last updated` never moved (LLM-tools,
        # 2026-11-21). With no commit to compare, it is all there is.
        last_change = last_code_commit_date(root, watched)
        if is_stale(status_date, last_change):
            findings.append(
                f"STATUS.md is stale: last updated {status_date.isoformat()}, "
                f"but code changed {last_change.isoformat()} (paths: {shown})"
            )
    if newer is None:
        notes.append(
            "note: no committed STATUS.md to compare against - staleness was "
            "checked by date only, which misses same-day commits"
        )

    if strict:
        dirty = dirty_paths(root)
        if dirty is not None:
            code_dirty = [
                p for p in dirty
                if p not in GATE_FILES
                and any(p == c or p.startswith(c + "/") for c in watched)
            ]
            if code_dirty and "STATUS.md" not in dirty:
                findings.append(
                    "code is modified but STATUS.md is not in the diff: "
                    + ", ".join(sorted(code_dirty)[:5])
                )

    return findings


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fail when STATUS.md has gone stale.")
    ap.add_argument("root", nargs="?", type=Path, default=Path("."))
    ap.add_argument("--strict", action="store_true",
                    help="also require STATUS.md in the diff when code is dirty")
    ap.add_argument("--path", action="append", dest="paths", metavar="DIR",
                    help="code path to watch, repeatable (default: AGENTS.md "
                         "'status-paths:', else every top-level code entry)")
    args = ap.parse_args(argv)

    root = args.root.resolve()
    notes: list[str] = []
    findings = check(root, args.paths, strict=args.strict, notes=notes)
    for note in notes:
        print(note)

    if findings:
        print("FAIL - STATUS.md:", *findings, sep="\n  ", file=sys.stderr)
        return 1
    print(f"OK - STATUS.md is current ({root})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
