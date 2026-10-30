#!/usr/bin/env python3
"""codediff — semantic summary of a git diff.

    codediff                    working tree vs HEAD
    codediff --staged           index vs HEAD
    codediff REF                working tree vs REF
    codediff A..B               B vs A          (A...B: B vs merge-base)

Sections: API changes (added/renamed public symbols, signature changes as
old → new), Behavior changes (modified bodies with cheap high-signal
patterns: changed literals/defaults `3 → 5`, added/removed conditionals and
calls), Doc changes (markdown heading deltas — sections added, removed, or
whose body or fenced code moved; structure, not semantics), Removed (deleted
symbols, noting deprecation markers), Tests (one counted line per test file —
nothing depends on a test name, so enumerating them would bury the real
surface change), Mechanical (formatting/comment-only, import reshuffles — one
line per file). Risk is a flat list of deterministic, individually
explainable flags — never an ordinal grade (see DECISIONS.md ADR-002 and
docs/decisions/0002).

Whatever is still left unanalyzed is reported as a share of the whole
change ("4 of 6 files, 61% of changed lines"), so the summary states its
own incompleteness rather than burying it in a trailing parenthetical.

Both sides of every file are parsed with repoindex's pure extraction
library (`extract(path, source)`, repoindex ADR-006), so before-versions
that exist only as git blobs use the exact machinery that built the index.
Read-only git plumbing throughout; deterministic and offline — the compact
delta an LLM narrator would need is exactly the `--json` output.
"""

import argparse
import difflib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from urllib.parse import quote

try:
    import tomllib
except ImportError:  # pragma: no cover - Python < 3.11
    tomllib = None

__version__ = "0.7.1"

# ADR-007: the token cap is on by default. A pre-commit summary is read
# while the context already holds the work that produced the diff, so it
# is the worst moment to spend thousands of tokens unasked. `--json` stays
# full (a truncated payload is not parseable); 0 restores unbounded text.
DEFAULT_MAX_TOKENS = 3000

DEFAULT_KEYWORDS = ("auth", "crypto", "payment", "migration",
                    "secret", "password", "credential")
DEFAULT_LARGE_DELTA = 5
DB_RELPATH = os.path.join(".repoindex", "index.db")
CONFIG_NAME = ".codediff.toml"

SECTION_ORDER = ("api", "behavior", "docs", "removed", "tests", "mechanical")
SECTION_TITLES = {"api": "API changes", "behavior": "Behavior changes",
                  "docs": "Doc changes", "removed": "Removed",
                  "tests": "Tests", "mechanical": "Mechanical"}

# Markdown has no symbols to extract, so it used to fall out as "not
# analyzed" — which understates any commit where the doc IS the artifact
# (spec repos, ADRs, a README contract changed alongside the code). The
# pass below reads structure, not semantics: which sections appeared,
# vanished, or had their body move.
_MD_EXTS = (".md", ".markdown", ".mdx")
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_MD_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
# Content above the first heading still belongs to somebody.
_MD_PREAMBLE = "(preamble)"

# Numbers only as whole tokens: the `32` in `u32` or `Vec2` is part of an
# identifier, and masking it made `u32` → `u64` compare equal, so a changed
# signature read as a body edit.
_LIT_RE = re.compile(r"(?<!\w)(?:\d+\.\d+|\d+)(?!\w)"
                     r"|'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"")
_TOKEN_RE = re.compile(
    r"\d+\.\d+|\d+|'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\"|\w+|\S")
_COND_RE = re.compile(r"^\s*(?:if|elif|else if|else\b|switch|case|match|"
                      r"when|\?\.)")
_IMPORT_LINE = {
    "python": re.compile(r"^\s*(?:import\s|from\s)"),
    "javascript": re.compile(r"^\s*(?:import[\s{(\"']|(?:const|let|var)\s.*"
                             r"=\s*require\(|export\s.*\sfrom\s)"),
    "typescript": re.compile(r"^\s*(?:import[\s{(\"']|(?:const|let|var)\s.*"
                             r"=\s*require\(|export\s.*\sfrom\s)"),
    "go": re.compile(r"^\s*(?:import\s|\"[\w./-]+\"$|_?\s*\"[\w./-]+\"$)"),
}
_DEPRECATED_RE = re.compile(r"deprecat", re.IGNORECASE)


class CodediffError(Exception):
    pass


_NEWLINE = re.compile(r"\r\n|\r|\n")


def _split_lines(text):
    """Lines as ast, git and editors number them. str.splitlines() also
    breaks on form feeds, \\x1c-\\x1e, \\x85 and U+2028/U+2029, so after a
    form-feed page break every later line number was off by one."""
    lines = _NEWLINE.split(text)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


# ------------------------------------------------------------- plumbing ---

def _git_env():
    """Environment for git discovery, with a ceiling on the upward walk.

    Without a ceiling, running this tool anywhere outside a project lets
    git climb all the way to $HOME. On a machine whose home directory is
    itself a repo (a dotfiles checkout - common, and true of this one),
    every such run silently adopts that repo and scans the entire home
    tree: observed as a multi-minute hang, not an error, which is the
    worst failure shape because it looks like the tool is working.

    Stopping at $HOME still finds every repo *below* it normally - the
    walk only stops once it reaches the ceiling. A repo located exactly
    at $HOME is the one case this excludes, so set CODEDIFF_NO_CEILING=1
    (or your own GIT_CEILING_DIRECTORIES, which is respected as-is) when
    that repo is the one you mean.
    """
    env = dict(os.environ)
    if _env_on("CODEDIFF_NO_CEILING") or "GIT_CEILING_DIRECTORIES" in env:
        return env
    home = os.path.expanduser("~")
    if home and os.path.isdir(home):
        env["GIT_CEILING_DIRECTORIES"] = home
    return env


def _env_on(name):
    """A switch variable is on unless unset, empty, 0, false, no or off:
    `=0` used to lift the ceiling too, the opposite of how it reads."""
    return os.environ.get(name, "").strip().lower() not in (
        "", "0", "false", "no", "off")


def _ceiling_hint():
    """Why discovery failed, when it was this tool's ceiling that stopped
    it: git's "not a git repository" is false for a repo at $HOME, which
    git itself sees, and nothing else pointed at the escape hatch."""
    env = _git_env()
    home = os.path.expanduser("~")
    if (env.get("GIT_CEILING_DIRECTORIES") == home
            and "GIT_CEILING_DIRECTORIES" not in os.environ
            and os.path.exists(os.path.join(home, ".git"))):
        return (" (git discovery stops at $HOME; set CODEDIFF_NO_CEILING=1 "
                "if the repo at %s is the one you mean)" % home)
    return ""


def _git(*args, ok_codes=(0,)):
    """Run one read-only git command; every call is a reproducible argv."""
    # diff.relative would re-root and restrict every diff to the cwd, and
    # paths here are joined to the toplevel (gitbrief pins the same).
    argv = ["git", "--no-optional-locks", "--no-pager",
            "-c", "color.ui=false", "-c", "core.quotepath=false",
            "-c", "diff.relative=false", *args]
    try:
        proc = subprocess.run(argv, capture_output=True, text=True,
                              encoding="utf-8", errors="replace",
                              env=_git_env())
    except FileNotFoundError:
        raise CodediffError("git binary not found on PATH")
    if proc.returncode not in ok_codes:
        msg = (proc.stderr or proc.stdout).strip().splitlines()
        raise CodediffError("git %s: %s" % (args[0], msg[0] if msg else
                                            "exit %d" % proc.returncode))
    return proc.stdout


def _est(lines):
    return sum(len(l.encode("utf-8", "replace")) + 1 for l in lines) // 4


def fit(levels, budget):
    """First (most detailed) level within budget, else the last.

    Levels are callables returning line lists, ordered most -> least
    detailed. Degradation is by whole levels, never mid-thought.
    """
    lines = levels[0]()
    if not budget or _est(lines) <= budget:
        return lines
    for level in levels[1:]:
        lines = level()
        if _est(lines) <= budget:
            return lines
    return lines


def _load_extract(lib_dir=None):
    """Import repoindex.extract: installed package, CODEDIFF_REPOINDEX (a
    directory containing the `repoindex` package), then the sibling
    checkout, so an uninstalled working copy still works."""
    candidates = []
    if lib_dir:
        candidates.append(lib_dir)
    env = os.environ.get("CODEDIFF_REPOINDEX")
    if env:
        candidates.append(env)
    candidates.append(os.path.normpath(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "repoindex")))
    try:
        from repoindex.extract import extract, detect_language
        return extract, detect_language
    except ImportError:
        pass
    for cand in candidates:
        if os.path.isdir(os.path.join(cand, "repoindex")):
            sys.path.insert(0, cand)
            try:
                from repoindex.extract import extract, detect_language
                return extract, detect_language
            except ImportError:
                sys.path.remove(cand)
    raise CodediffError(
        "cannot import repoindex.extract (install repoindex, set "
        "CODEDIFF_REPOINDEX to its checkout dir, or keep the sibling "
        "tools/repoindex checkout)")


# ------------------------------------------------------- target resolve ---

_EMPTY_TREE = {"sha1": "4b825dc642cb6eb9a060e54bf8d69288fbee4904",
               "sha256": "6ef19b41225c5369f1c104d45d8d85efa9b057b53b14b4b9"
                         "b939dd74decc5321"}


def _empty_tree():
    """The empty tree's id in this repo's object format: what a first
    commit is reviewed against when HEAD names nothing yet."""
    fmt = _git("rev-parse", "--show-object-format", ok_codes=(0, 128,
                                                              129)).strip()
    return _EMPTY_TREE.get(fmt, _EMPTY_TREE["sha1"])


def _head_exists():
    return _git("rev-parse", "--verify", "-q", "HEAD",
                ok_codes=(0, 1)).strip() != ""


def resolve_target(target, staged):
    """(before_rev, after_rev, label). after_rev None = working tree,
    ':0' = the index."""
    if staged and target:
        raise CodediffError("--staged takes no revision argument")
    if not target and not _head_exists():
        # An unborn branch: the bare `HEAD` default reached git as a path
        # and the error read like a bug. The empty tree is what a first
        # commit's review is against.
        return (_empty_tree(), ":0" if staged else None,
                "%s vs empty tree (no commits yet)"
                % ("staged" if staged else "working tree"))
    if staged:
        return "HEAD", ":0", "staged vs HEAD"
    if not target:
        return "HEAD", None, "working tree vs HEAD"
    if "..." in target:
        a, b = target.split("...", 1)
        a, b = _one_rev(a or "HEAD"), _one_rev(b or "HEAD")
        base = _git("merge-base", a, b).strip()
        return base, b, "%s vs merge-base(%s, %s)" % (b, a, b)
    if ".." in target:
        a, b = target.split("..", 1)
        a, b = _one_rev(a or "HEAD"), _one_rev(b or "HEAD")
        return a, b, "%s vs %s" % (b, a)
    return _one_rev(target), None, "working tree vs %s" % target


def _one_rev(spec):
    """`spec` itself, once git agrees it names exactly one revision.

    `rev-parse --verify` exits 1 on `HEAD^@` or `HEAD^!` but still prints
    every revision they expand to, so testing stdout alone accepted them,
    and the label then claimed a diff against one revision that was really
    `git diff <p1> <p2>`."""
    try:
        out = _git("rev-parse", "--verify", "-q", spec).split()
    except CodediffError:
        out = []
    if len(out) != 1:
        if "HEAD" in spec and not _head_exists():
            raise CodediffError("no commits yet; %s names nothing (run "
                                "codediff with no revision to review "
                                "against the empty tree)" % spec)
        raise CodediffError("unknown revision: %s (expected one revision "
                            "or A..B)" % spec)
    return spec


def changed_files(before_rev, after_rev):
    """[{status, path, old}] from name-status with rename detection on
    (unlike gitbrief: a rename IS the semantic fact here)."""
    # -z everywhere: without it git C-quotes a path holding a tab, quote or
    # backslash (and status quotes spaces too), and the quotes became part
    # of the path, so the file could be neither read nor language-detected.
    out = _git("diff", "--name-status", "-z", "-M", *_rev_args(before_rev,
                                                              after_rev))
    entries = []
    toks = out.split("\0")
    i = 0
    while i < len(toks) and toks[i]:
        code = toks[i][:1]
        if code in ("R", "C"):
            old, new = toks[i + 1], toks[i + 2]
            i += 3
            if code == "R":
                entries.append({"status": "R", "path": new, "old": old})
            else:
                entries.append({"status": "A", "path": new, "old": None})
            continue
        path = toks[i + 1]
        i += 2
        if code in ("A", "M", "D", "T"):
            entries.append({"status": "M" if code == "T" else code,
                            "path": path, "old": None})
    if after_rev is None:  # working tree: untracked files are additions
        out = _git("status", "--porcelain=v1", "-z", "-uall", "--no-renames")
        for rec in out.split("\0"):
            # the index db mutates on every implicit update; listing it
            # would make back-to-back runs disagree
            if rec.startswith("?? ") and not rec[3:].startswith(
                    ".repoindex/"):
                entries.append({"status": "A", "path": rec[3:],
                                "old": None, "untracked": True})
    entries.sort(key=lambda e: e["path"])
    return entries


def _blob_spec(rev, path):
    return ":%s" % path if rev == ":0" else "%s:%s" % (rev, path)


def _read_blobs(specs):
    """{spec: text} for every `rev:path` through one `git cat-file --batch`.

    One `git show` per file side was 3000 process spawns on a 1500-file
    diff, and on Windows each costs tens of milliseconds: ~3.5 minutes of
    apparent hang before the first byte of output. A spec cat-file cannot
    take on one line (a path holding a newline) is left for `_content` to
    read on its own; a missing one is ''."""
    specs = [s for s in dict.fromkeys(specs) if "\n" not in s and
             "\r" not in s]
    if not specs:
        return {}
    argv = ["git", "--no-optional-locks", "cat-file", "--batch"]
    try:
        proc = subprocess.run(argv, input="\n".join(specs).encode("utf-8")
                              + b"\n", capture_output=True, env=_git_env())
    except FileNotFoundError:
        raise CodediffError("git binary not found on PATH")
    if proc.returncode != 0:
        msg = proc.stderr.decode("utf-8", "replace").strip().splitlines()
        raise CodediffError("git cat-file: %s" % (msg[0] if msg else
                                                  "exit %d" % proc.returncode))
    out, pos, blobs = proc.stdout, 0, {}
    for spec in specs:
        eol = out.index(b"\n", pos)
        header = out[pos:eol].split()
        pos = eol + 1
        if len(header) != 3 or header[1] in (b"missing", b"ambiguous"):
            blobs[spec] = ""
            continue
        size = int(header[2])
        data = out[pos:pos + size]
        pos += size + 1  # the content is followed by one LF
        text = data.decode("utf-8", "replace") if header[1] == b"blob" \
            else ""
        # what text-mode `git show` gave: universal newlines
        blobs[spec] = text.replace("\r\n", "\n").replace("\r", "\n")
    return blobs


def _content(rev, path, root, blobs=None):
    """File content at rev; None = working tree, ':0' = index. Empty
    string when the path does not exist on that side. Git paths are
    root-relative, so worktree reads must resolve against root, not cwd.
    `blobs` is a `_read_blobs` result to take the content from."""
    if blobs and rev is not None and _blob_spec(rev, path) in blobs:
        out = blobs[_blob_spec(rev, path)]
        return out[1:] if out.startswith("﻿") else out
    if rev is None:
        try:
            with open(os.path.join(root, path.replace("/", os.sep)),
                      "r", encoding="utf-8-sig", errors="replace") as fh:
                return fh.read()
        except OSError:
            return ""
    out = _git("show", _blob_spec(rev, path), ok_codes=(0, 128))
    # A byte-order mark is U+FEFF to ast.parse: both sides failed to parse,
    # every symbol vanished, and a real change summarized as nothing.
    return out[1:] if out.startswith("﻿") else out


# ------------------------------------------------------ symbol analysis ---

def _local(qualname):
    return qualname.split("::", 1)[1] if "::" in qualname else qualname


_BRACE_LANGS = ("javascript", "typescript", "go")


def _fix_spans(ef, src, lang):
    """Widen one-line JS/TS/Go symbol spans to the closing brace.

    repoindex reports `line_end == line_start` for these languages, so a
    body line sat inside no span: every body edit in a named function read
    as `module-level code changed`. A span repoindex already widened is
    left alone."""
    if lang not in _BRACE_LANGS:
        return
    starts = None
    for sym in ef.symbols:
        if sym.line_end != sym.line_start:
            continue
        if starts is None:
            starts = [0]
            for m in _NEWLINE.finditer(src):
                starts.append(m.end())
        if sym.line_start - 1 < len(starts):
            sym.line_end = _brace_end(src, starts[sym.line_start - 1],
                                      sym.line_start, lang)


def _brace_end(src, i, line, lang):
    """Line of the `}` closing the first top-level `{` of a declaration
    starting at src[i]; `line` (the start) when the header ends first — a
    `;`, or the end of a line outside every paren, before any `{`."""
    n, parens, depth, cur = len(src), 0, 0, line
    js = lang in ("javascript", "typescript")
    last, word_open = "", False  # previous token, as in _code_skeleton
    while i < n:
        ch = src[i]
        nxt = src[i + 1] if i + 1 < n else ""
        if ch == "\n":
            if depth == 0 and parens <= 0:
                return line
            cur += 1
        elif ch == "/" and nxt == "/":
            end = src.find("\n", i)
            i = n if end == -1 else end
            continue
        elif ch == "/" and nxt == "*":
            end = src.find("*/", i + 2)
            j = n if end == -1 else end + 2
            cur += src.count("\n", i, j)
            i = j
            continue
        elif ch in "'\"`" or (js and ch == "/" and _regex_can_start(last)):
            # A regex is a literal too: the `}` of `/\}/` closed the body.
            j = _literal_end(src, i, escapes=not (ch == "`" and lang == "go"))
            if j != -1:
                cur += src.count("\n", i, j)
                last, word_open = '"', False
                i = j
                continue
        elif ch in "([":
            parens += 1
        elif ch in ")]":
            parens -= 1
        elif ch == ";" and depth == 0 and parens <= 0:
            return line
        elif ch == "{" and (depth or parens <= 0):
            depth += 1
        elif ch == "}" and depth:
            depth -= 1
            if depth == 0:
                return cur
        if ch.isspace():
            word_open = False
        else:
            is_word = ch.isalnum() or ch in "_$"
            last = last + ch if is_word and word_open else ch
            word_open = is_word
        i += 1
    return line


def _body_lines(lines, sym):
    return lines[sym.line_start - 1:sym.line_end]


def _norm(body_lines):
    return [l.strip() for l in body_lines if l.strip()]


def _py_code(line):
    """(text, skeleton) of one Python line: the line minus its comment, and
    that with string-literal contents removed. Splitting on a bare `#` cut
    `def paint(color="#fff"):` at the quote, the parens never balanced, and
    the "signature" ran on into the body — so a body edit was reported as a
    changed default."""
    text, skel, quote, i = [], [], None, 0
    while i < len(line):
        ch = line[i]
        if quote:
            text.append(ch)
            if ch == "\\" and i + 1 < len(line):
                text.append(line[i + 1])
                i += 2
                continue
            if ch == quote:
                quote = None
                skel.append(ch)
        elif ch == "#":
            break
        else:
            text.append(ch)
            skel.append(ch)
            if ch in "'\"":
                quote = ch
        i += 1
    return "".join(text).rstrip(), "".join(skel).rstrip()


def _signature(lines, sym, lang):
    """Header text of a symbol, from source the tool already holds (the
    index stores no signatures -- rq ADR-006). Heuristic by design."""
    i = sym.line_start - 1
    if i >= len(lines):
        return ""
    if lang == "python":
        parts, depth = [], 0
        for j in range(i, min(i + 10, len(lines))):
            line, skel = _py_code(lines[j])
            parts.append(line.strip())
            depth += skel.count("(") - skel.count(")")
            if depth <= 0 and skel.endswith(":"):
                break
        return " ".join(p for p in parts if p)
    return lines[i].split("{")[0].strip()


def _mask_literals(text):
    return _LIT_RE.sub("\x00", text)


def _literal_pairs(old_line, new_line):
    """(old, new) literal pairs when the two lines differ only in
    literal-shaped tokens; [] otherwise."""
    old_t = _TOKEN_RE.findall(old_line)
    new_t = _TOKEN_RE.findall(new_line)
    if len(old_t) != len(new_t):
        return []
    pairs = []
    for a, b in zip(old_t, new_t):
        if a == b:
            continue
        if _LIT_RE.fullmatch(a) and _LIT_RE.fullmatch(b):
            pairs.append((a, b))
        else:
            return []
    return pairs


def _calls_in(ef, sym):
    names = {}
    for ref in ef.refs:
        if (ref.kind == "call" and ref.to_name != "<dynamic>"
                and sym.line_start <= ref.line <= sym.line_end):
            names[ref.to_name] = names.get(ref.to_name, 0) + 1
    return names


def _body_details(b_lines, a_lines, ef_b, ef_a, sym_b, sym_a):
    """Cheap high-signal patterns in a modified body: literal changes,
    conditional count delta, call-set delta. Returns (details, line).
    The line anchors at the symbol header: normalized-diff indexes don't
    map exactly back to file lines, and pretending otherwise would break
    the follow-up-with-xread contract."""
    nb = _norm(_body_lines(b_lines, sym_b))
    na = _norm(_body_lines(a_lines, sym_a))
    details = []
    sm = difflib.SequenceMatcher(a=nb, b=na, autojunk=False)
    added, dropped = [], []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "replace" and (i2 - i1) == (j2 - j1):
            any_pairs = False
            for off in range(i2 - i1):
                pairs = _literal_pairs(nb[i1 + off], na[j1 + off])
                for old, new in pairs[:3]:
                    details.append("%s → %s" % (old, new))
                any_pairs = any_pairs or bool(pairs)
            if not any_pairs:
                dropped += nb[i1:i2]
                added += na[j1:j2]
        elif tag == "delete":
            dropped += nb[i1:i2]
        elif tag == "insert":
            added += na[j1:j2]
    plus_cond = sum(1 for l in added if _COND_RE.match(l))
    minus_cond = sum(1 for l in dropped if _COND_RE.match(l))
    if plus_cond:
        details.append("+%d conditional%s" % (plus_cond,
                                              "" if plus_cond == 1 else "s"))
    if minus_cond:
        details.append("-%d conditional%s" % (minus_cond,
                                              "" if minus_cond == 1 else "s"))
    calls_b = _calls_in(ef_b, sym_b)
    calls_a = _calls_in(ef_a, sym_a)
    new_calls = sorted(n for n in calls_a if n not in calls_b)
    gone_calls = sorted(n for n in calls_b if n not in calls_a)
    if new_calls:
        details.append("+call: " + ", ".join(new_calls[:3]))
    if gone_calls:
        details.append("-call: " + ", ".join(gone_calls[:3]))
    return details, sym_a.line_start


def _without_docstrings(lines, sym):
    """ast dump of one Python symbol's source with every docstring removed,
    or None when it does not parse on its own."""
    import ast
    import textwrap
    src = textwrap.dedent("\n".join(_body_lines(lines, sym)))
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                              ast.ClassDef)) and body
                and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            node.body = body[1:] or [ast.Pass()]
    return ast.dump(tree)


def _docstring_only(b_lines, a_lines, sb, sa):
    """True when two versions of a Python symbol differ only in their
    docstrings. A docstring edit was filed under Behavior changes, a false
    positive for the reviewer scanning that section."""
    before = _without_docstrings(b_lines, sb)
    return before is not None and before == _without_docstrings(a_lines, sa)


def _is_deprecated(lines, sym):
    lo = max(0, sym.line_start - 3)  # decorators/comments just above
    text = "\n".join(lines[lo:sym.line_end])
    return bool(_DEPRECATED_RE.search(text))


def _display(name, sym):
    return name + "()" if sym.kind in ("func", "method") else name


def _mechanical_kind(before_src, after_src, ef_b, ef_a, lang):
    """'formatting/comment-only', 'imports reshuffled', or None."""
    b_lines = [l.strip() for l in _split_lines(before_src)]
    a_lines = [l.strip() for l in _split_lines(after_src)]
    changed = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            a=b_lines, b=a_lines, autojunk=False).get_opcodes():
        if tag != "equal":
            changed += [l for l in b_lines[i1:i2] if l]
            changed += [l for l in a_lines[j1:j2] if l]
    imp_re = _IMPORT_LINE.get(lang)
    if changed and imp_re and all(imp_re.match(l) for l in changed):
        key = lambda ef: sorted((i.module, i.symbol or "", i.alias or "")
                                for i in ef.imports)
        if key(ef_b) == key(ef_a):
            return "imports reshuffled"
    if lang == "python":
        import ast
        try:
            if ast.dump(ast.parse(before_src)) == ast.dump(
                    ast.parse(after_src)):
                return "formatting/comment-only"
        except SyntaxError:
            return None
        return None
    if _code_skeleton(before_src, lang) == _code_skeleton(after_src, lang):
        return "formatting/comment-only"
    return None


# A `/` after one of these (or at the start) opens a JS regex literal, not a
# division: the classic heuristic, good enough because a miss only keeps text.
_REGEX_PRECEDERS = set("(,=:[!&|?{};+-*%~^")
_REGEX_KEYWORDS = ("return", "typeof", "case", "do", "else", "in", "of",
                   "new", "delete", "void", "throw", "yield", "await",
                   "instanceof")


def _code_skeleton(src, lang, literals=True):
    """`src` without comments or whitespace, literals kept verbatim (or
    dropped with `literals=False`: the view conformance/ compares with the
    other tools' JS/TS scanners).

    One pass that knows where strings, template literals and regex literals
    end, so a `//` inside `"https://..."` is text and not a comment. A regex
    that stripped comments without knowing that ate everything after the
    `//`, and a changed URL read as a comment-only edit.
    """
    out = []
    i, n = 0, len(src)
    js = lang in ("javascript", "typescript")
    last = ""  # previous token: a word, one punctuation char, or '"'
    word_open = False  # is `last` a word that the next word char extends?
    while i < n:
        ch = src[i]
        if ch.isspace():
            i += 1
            word_open = False
            continue
        nxt = src[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "/":
            end = src.find("\n", i)
            i = n if end == -1 else end
            continue
        if ch == "/" and nxt == "*":
            end = src.find("*/", i + 2)
            i = n if end == -1 else end + 2
            continue
        if ch in "'\"`" or (js and ch == "/" and _regex_can_start(last)):
            j = _literal_end(src, i, escapes=not (ch == "`" and lang == "go"))
            if j != -1:
                if literals:
                    out.append(src[i:j])
                last, word_open = '"', False
                i = j
                continue
        out.append(ch)
        is_word = ch.isalnum() or ch in "_$"
        last = last + ch if is_word and word_open else ch
        word_open = is_word
        i += 1
    return "".join(out)


def _regex_can_start(last):
    return not last or last in _REGEX_PRECEDERS or last in _REGEX_KEYWORDS


def _literal_end(src, i, escapes=True):
    """Index just past the literal opening at src[i].

    Quotes stop at a newline (unterminated: the rest of the line is kept as
    text, which can only make a change look less mechanical); backticks
    span lines. Inside a regex, `/` in a `[...]` class does not close it,
    and a regex with no closing `/` on its line gives -1: the `/` was a
    division, as the other tools' scanners read it.
    """
    quote, j, n = src[i], i + 1, len(src)
    in_class = False
    while j < n:
        c = src[j]
        if c == "\\" and escapes:
            j += 2
            continue
        if c == "\n" and quote != "`":
            return -1 if quote == "/" else j
        if quote == "/":
            if c == "[":
                in_class = True
            elif c == "]":
                in_class = False
            elif c == "/" and not in_class:
                j += 1
                while j < n and (src[j].isalnum() or src[j] in "_$"):
                    j += 1  # flags belong to the literal
                return j
        elif c == quote:
            return j + 1
        j += 1
    return -1 if quote == "/" else n


def _is_test_symbol(name, sym):
    leaf = name.split(".")[-1]
    return sym.kind == "func" and leaf.lower().startswith("test")


def _test_summary(before, after, b_lines, a_lines):
    """One line's worth of counts for a test file. Nothing depends on a test
    name, so enumerating them would bury the change's real surface under
    noise that grows with how well the change is tested."""
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    changed = [n for n in sorted(set(before) & set(after))
               if _norm(_body_lines(b_lines, before[n]))
               != _norm(_body_lines(a_lines, after[n]))]

    def split(names, table):
        tests = [n for n in names if _is_test_symbol(n, table[n])]
        return len(tests), len(names) - len(tests)

    parts = []
    for label, names, table in (("+", added, after), ("-", removed, before),
                                ("~", changed, after)):
        n_test, n_helper = split(names, table)
        if n_test:
            parts.append("%s%d test%s" % (label, n_test,
                                          "" if n_test == 1 else "s"))
        if n_helper:
            parts.append("%s%d helper%s" % (label, n_helper,
                                            "" if n_helper == 1 else "s"))
    return ", ".join(parts)


def analyze_file(entry, before_src, after_src, extract, lang, out):
    """Classify one changed file into the sections (dict lists in `out`).
    Every entry: {text, path, line, public}."""
    path = entry["path"]

    def add(section, text, line, public=False):
        out[section].append({"text": text, "path": path, "line": line,
                             "public": public})

    if entry["status"] == "R":
        add("mechanical", "file renamed from %s" % entry["old"], 1)
        if _norm(_split_lines(before_src)) == _norm(_split_lines(after_src)):
            return
    # Same path label on both sides so qualnames join (repoindex ADR-006:
    # deterministic qualnames are the before/after key). Extracted once:
    # the mechanical check used to parse both sides and then throw them away.
    ef_b = extract(path, before_src, lang)
    ef_a = extract(path, after_src, lang)
    _fix_spans(ef_b, before_src, lang)
    _fix_spans(ef_a, after_src, lang)
    if entry["status"] == "M":
        kind = _mechanical_kind(before_src, after_src, ef_b, ef_a, lang)
        if kind:
            add("mechanical", kind, 1)
            return
    b_lines = _split_lines(before_src)
    a_lines = _split_lines(after_src)
    _attach_decorators(ef_b, b_lines, lang)
    _attach_decorators(ef_a, a_lines, lang)
    before = {_local(s.qualname): s for s in ef_b.symbols}
    after = {_local(s.qualname): s for s in ef_a.symbols}

    if _is_test_path(path):
        summary = _test_summary(before, after, b_lines, a_lines)
        add("tests", summary or "changed outside any test symbol", 1)
        return

    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    common = sorted(set(before) & set(after))

    # renames: same kind, same nontrivial body below the header
    renamed = {}  # old -> new
    for old in list(removed):
        for new in list(added):
            if new in renamed.values():
                continue
            sb, sa = before[old], after[new]
            if sb.kind != sa.kind or sb.kind == "const":
                continue
            body_b = _norm(_body_lines(b_lines, sb)[1:])
            body_a = _norm(_body_lines(a_lines, sa)[1:])
            if body_b and body_b == body_a:
                renamed[old] = new
                break
    for old, new in sorted(renamed.items()):
        sa = after[new]
        public = before[old].exported or sa.exported
        add("api", "~ %s → %s (renamed)" % (old, new), sa.line_start,
            public=public)
        removed.remove(old)
        added.remove(new)

    for name in added:
        sym = after[name]
        label = "+ %s (%s)" % (_display(name, sym), sym.kind)
        if sym.exported:
            add("api", label, sym.line_start, public=True)
        else:
            add("behavior", label + " (private)", sym.line_start)

    for name in removed:
        sym = before[name]
        notes = []
        if sym.exported:
            notes.append("public")
        if _is_deprecated(b_lines, sym):
            notes.append("was deprecated")
        suffix = " (%s)" % ", ".join([sym.kind] + notes)
        add("removed", "- %s%s" % (_display(name, sym), suffix),
            sym.line_start, public=sym.exported)

    def same(n):
        return (before[n].decorators == after[n].decorators
                and _norm(_body_lines(b_lines, before[n]))
                == _norm(_body_lines(a_lines, after[n])))

    for name in common:
        sb, sa = before[name], after[name]
        deco = _decorator_delta(sb.decorators, sa.decorators)
        if deco:
            public = sa.exported or sb.exported
            add("api" if public else "behavior", "~ %s  %s"
                % (_display(name, sa), deco), sa.deco_start, public=public)
        if _norm(_body_lines(b_lines, sb)) == _norm(_body_lines(a_lines, sa)):
            continue
        if sa.kind == "const":
            details, line = _body_details(b_lines, a_lines, ef_b, ef_a,
                                          sb, sa)
            add("behavior", "~ %s  %s" % (name, ", ".join(details)
                                          if details else "value changed"),
                line)
            continue
        if lang == "python" and _docstring_only(b_lines, a_lines, sb, sa):
            add("mechanical", "~ %s  docstring changed"
                % _display(name, sa), sa.line_start)
            continue
        sig_b = _signature(b_lines, sb, lang)
        sig_a = _signature(a_lines, sa, lang)
        sig_changed = False
        if sig_b != sig_a:
            if _mask_literals(sig_b) != _mask_literals(sig_a):
                section = "api" if (sa.exported or sb.exported) else "behavior"
                add(section, "~ %s → %s" % (sig_b, sig_a), sa.line_start,
                    public=sa.exported or sb.exported)
                sig_changed = True
            else:
                pairs = _literal_pairs(sig_b, sig_a)
                for old, new in pairs[:3]:
                    add("behavior", "~ %s  default %s → %s"
                        % (_display(name, sa), old, new), sa.line_start)
                sig_changed = bool(pairs)
        # python signatures can span lines; compare below the full header
        skip_b = _sig_line_count(b_lines, sb) if lang == "python" else 1
        skip_a = _sig_line_count(a_lines, sa) if lang == "python" else 1
        header_only = (_norm(_body_lines(b_lines, sb)[skip_b:])
                       == _norm(_body_lines(a_lines, sa)[skip_a:]))
        if sig_changed and header_only:
            continue
        owner, at = name, None
        if lang == "python" and sa.kind == "class":
            hit = _nested_changes(name, sb, sa, b_lines, a_lines,
                                  set(before) | set(after), add)
            if hit is None:
                continue
            owner, at = hit
        details, line = _body_details(b_lines, a_lines, ef_b, ef_a, sb, sa)
        line = at or line
        shown = _display(name, sa) if owner == name else owner + "()"
        add("behavior", "~ %s  %s" % (shown, ", ".join(details) if details
                                      else "body changed"), line)

    unchanged = [n for n in common if same(n)]
    for name in _moved(unchanged, lambda n: before[n].line_start,
                       lambda n: after[n].line_start,
                       lambda n, p: n.startswith(p + ".")):
        add("mechanical", "%s moved (no content change)"
            % _display(name, after[name]), after[name].line_start)

    line = _module_level_change(b_lines, a_lines, ef_b, ef_a, lang)
    if line:
        add("behavior", "~ module-level code changed", line)


_PY_DEF_RE = re.compile(r"^(\s*)(?:async\s+)?(def|class)\s+(\w+)")


def _attach_decorators(ef, lines, lang):
    """`decorators` (stripped `@...` lines just above the header) and
    `deco_start` on every symbol. repoindex starts a span at the `def`, so
    an added `@functools.lru_cache` sat outside every symbol and read as
    `module-level code changed`, though it changes what `beta` is."""
    for sym in ef.symbols:
        deco, i = [], sym.line_start - 2
        if lang in ("python", "javascript", "typescript"):
            while i >= 0 and lines[i].strip().startswith("@"):
                deco.insert(0, lines[i].strip())
                i -= 1
        sym.decorators = deco
        sym.deco_start = i + 2


def _decorator_delta(old, new):
    """'decorator added: @x, decorator removed: @y', or '' when equal."""
    if old == new:
        return ""
    parts = ["decorator added: " + d for d in new if d not in old]
    parts += ["decorator removed: " + d for d in old if d not in new]
    return ", ".join(parts) or "decorators reordered"


class _At:
    """A symbol-shaped line anchor for the header helpers."""
    def __init__(self, line_start):
        self.line_start = line_start


def _py_owners(lines, sym, name):
    """{line: (owner, is_header)} over a Python symbol's span, plus
    {owner: (header line, kind)} for every def/class nested in it.

    repoindex extracts one level of methods, so `Outer.Inner.m` does not
    exist as a symbol and every change inside it fell to `Outer`. Nesting
    is read from indentation, the way header text already is: a heuristic
    over source the tool holds, not a second parser (ADR-001)."""
    owners, headers, stack = {}, {}, []
    pending = 0  # header lines still to come (multi-line signatures)
    for n in range(sym.line_start + 1, sym.line_end + 1):
        text = lines[n - 1]
        if not text.strip():
            continue
        if pending:
            owners[n] = (stack[-1][1], True)
            pending -= 1
            continue
        indent = len(text) - len(text.lstrip())
        while stack and indent <= stack[-1][0]:
            stack.pop()
        m = _PY_DEF_RE.match(text)
        if m:
            qual = (stack[-1][1] if stack else name) + "." + m.group(3)
            stack.append((indent, qual))
            headers.setdefault(qual, (n, "method" if m.group(2) == "def"
                                      else "class"))
            owners[n] = (qual, True)
            pending = _sig_line_count(lines, _At(n)) - 1
        else:
            owners[n] = (stack[-1][1] if stack else name, False)
    return owners, headers


def _nested_changes(name, sb, sa, b_lines, a_lines, extracted, add):
    """Report changes to defs nested deeper than repoindex extracts, and
    return (owner, line) for the rest of the change: a nested qualname and
    its header line when all of it sits inside one such def, (`name`, None)
    when it is spread out or touches an extracted child, None when nothing
    is left to report."""
    own_b, hdr_b = _py_owners(b_lines, sb, name)
    own_a, hdr_a = _py_owners(a_lines, sa, name)

    def nested(q):
        return q != name and q not in extracted

    public = sa.exported or sb.exported
    reported = set()
    for q in sorted(set(hdr_b) | set(hdr_a)):
        if not nested(q):
            continue
        leaf_public = public and not any(
            p.startswith("_") for p in q.split(".")[1:])
        if q not in hdr_b:
            add("api" if leaf_public else "behavior", "+ %s() (%s)"
                % (q, hdr_a[q][1]), hdr_a[q][0], public=leaf_public)
            reported.add(q)
            continue
        if q not in hdr_a:
            add("removed", "- %s() (%s)" % (q, hdr_b[q][1]), hdr_b[q][0],
                public=leaf_public)
            reported.add(q)
            continue
        sig_b = _signature(b_lines, _At(hdr_b[q][0]), "python")
        sig_a = _signature(a_lines, _At(hdr_a[q][0]), "python")
        if sig_b == sig_a:
            continue
        reported.add(q)
        if _mask_literals(sig_b) != _mask_literals(sig_a):
            add("api" if leaf_public else "behavior", "~ %s()  %s → %s"
                % (q, sig_b, sig_a), hdr_a[q][0], public=leaf_public)
        else:
            pairs = _literal_pairs(sig_b, sig_a) or [(sig_b, sig_a)]
            for old, new in pairs[:3]:
                add("behavior", "~ %s()  default %s → %s" % (q, old, new),
                    hdr_a[q][0])
    left = set()
    nb = [l.strip() for l in b_lines[sb.line_start:sb.line_end]]
    na = [l.strip() for l in a_lines[sa.line_start:sa.line_end]]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            a=nb, b=na, autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        for own, lo, hi, base in ((own_b, i1, i2, sb), (own_a, j1, j2, sa)):
            for k in range(lo, hi):
                hit = own.get(base.line_start + 1 + k)
                if hit is None:
                    continue
                q, is_header = hit
                if q in reported and (is_header or q not in hdr_b
                                      or q not in hdr_a):
                    continue
                left.add(q if nested(q) else name)
    if not left:
        return None
    if len(left) == 1:
        q = left.pop()
        return q, hdr_a[q][0] if q in hdr_a else None
    return name, None


def _moved(names, pos_b, pos_a, inside):
    """Names whose order relative to the others changed, outermost only.

    The longest run kept in order is the stable part; whatever falls outside
    it moved. Pairing by name finds identical bodies on both sides, so
    without this a reorder emitted nothing, while the header still counted
    the file. A child of a moved parent (`Box.open` under `Box`) moved with
    it and is not listed again."""
    old = sorted(names, key=pos_b)
    new = sorted(names, key=pos_a)
    kept = set()
    for blk in difflib.SequenceMatcher(a=old, b=new,
                                       autojunk=False).get_matching_blocks():
        kept.update(old[blk.a:blk.a + blk.size])
    moved = [n for n in new if n not in kept]
    return [n for n in moved
            if not any(inside(n, p) for p in moved if p != n)]


_COMMENT_START = ("#", "//", "/*", "*")


def _module_level_change(b_lines, a_lines, ef_b, ef_a, lang):
    """First after-side line of a code change outside every symbol, or None.

    Symbols are what repoindex extracts, and a plain `export const URL =
    "..."` or a top-level statement is not one. Without this check such a
    change produced no entry at all, while the header still counted the
    file. Blank, comment and import lines are left out: the first two are
    not behavior, and imports are reported with the code that uses them.
    """
    def spans(ef):
        return [(getattr(s, "deco_start", s.line_start), s.line_end)
                for s in ef.symbols]

    def outside(lines, lo, hi, sp):
        imp_re = _IMPORT_LINE.get(lang)
        for n in range(lo + 1, hi + 1):
            text = lines[n - 1].strip()
            if (not text or text.startswith(_COMMENT_START)
                    or (imp_re and imp_re.match(text))):
                continue
            if not any(a <= n <= b for a, b in sp):
                return True
        return False

    sp_b, sp_a = spans(ef_b), spans(ef_a)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(
            a=[l.strip() for l in b_lines], b=[l.strip() for l in a_lines],
            autojunk=False).get_opcodes():
        if tag == "equal":
            continue
        if (outside(a_lines, j1, j2, sp_a)
                or outside(b_lines, i1, i2, sp_b)):
            return max(1, min(j1 + 1, len(a_lines)))
    return None


def _never_silent(entry, out, n_before, lang):
    """One line for a changed file that produced no entry.

    A real diff that summarizes as nothing cannot be told apart from a bug,
    and reads as "nothing to review". What is left once symbols, moves and
    module-level code are accounted for is imports, comments and blank lines
    (markdown: whitespace), so it is named — under Behavior for code, since
    an import can change what runs."""
    if sum(len(v) for v in out.values()) > n_before:
        return
    rec = {"path": entry["path"], "line": 1, "public": False}
    if lang is None:
        out["mechanical"].append(dict(rec, text="whitespace-only"))
    else:
        out["behavior"].append(dict(
            rec, text="~ changed outside every analyzed symbol (imports, "
                      "comments or blank lines)"))


def _is_markdown(path):
    return path.lower().endswith(_MD_EXTS)


def _md_sections(src):
    """[{key, title, line, body, code}] for one markdown file.

    `group` is the heading path (level and title of every ancestor), so the
    `### Fixed` under `## [1.2.2]` is not the one under `## [1.2.1]`; `key`
    adds an occurrence index for a title repeated under one parent. `code` is the
    section's fenced-block lines, tracked separately: a changed command in
    a README or AGENTS.md block is executable content, and the
    highest-value markdown edit to surface.
    """
    sections, seen, trail = [], {}, []
    cur = {"key": _MD_PREAMBLE, "group": _MD_PREAMBLE,
           "title": _MD_PREAMBLE, "line": 1, "body": [], "code": []}
    fence = None
    for i, line in enumerate(_split_lines(src), 1):
        m = _MD_FENCE_RE.match(line)
        if m:
            marker = m.group(1)[0]
            if fence is None:
                fence = marker
            elif fence == marker:
                fence = None
            cur["code"].append(line.strip())
            continue
        if fence is not None:
            cur["code"].append(line.strip())
            continue
        h = _MD_HEADING_RE.match(line)
        if not h:
            if line.strip():
                cur["body"].append(line.strip())
            continue
        if cur["body"] or cur["code"] or cur["key"] != _MD_PREAMBLE:
            sections.append(cur)
        level, title = len(h.group(1)), h.group(2).strip()
        while trail and trail[-1][0] >= level:
            trail.pop()
        trail.append((level, title))
        group = "/".join("%d:%s" % t for t in trail)
        n = seen[group] = seen.get(group, 0) + 1
        cur = {"key": "%s/%d" % (group, n), "group": group, "title": title,
               "line": i, "body": [], "code": []}
    if cur["body"] or cur["code"] or cur["key"] != _MD_PREAMBLE:
        sections.append(cur)
    return sections


def _pair_sections(before, after):
    """([(old, new)], added, removed), all in document order.

    Sections pair within a heading-path group. Where a group repeats (two
    `### Added` under one version), identical sections pair first, then the
    most similar, then what is left in order: an insertion then reads as one
    new section instead of shifting every later pairing by one.
    """
    def by_group(secs):
        groups = {}
        for s in secs:
            groups.setdefault(s["group"], []).append(s)
        return groups

    bg, ag = by_group(before), by_group(after)
    match = {}  # id(new) -> old
    for group, news in ag.items():
        olds = bg.get(group, [])
        free_o, free_n = list(olds), list(news)
        content = lambda s: (s["body"], s["code"])
        for n in list(free_n):
            for o in free_o:
                if content(o) == content(n):
                    match[id(n)] = o
                    free_o.remove(o)
                    free_n.remove(n)
                    break
        scored = sorted(
            ((difflib.SequenceMatcher(
                None, o["body"] + o["code"], n["body"] + n["code"],
                autojunk=False).ratio(), -j, -k, o, n)
             for j, o in enumerate(free_o) for k, n in enumerate(free_n)),
            key=lambda t: t[:3], reverse=True)
        for ratio, _, _, o, n in scored:
            if ratio >= 0.5 and o in free_o and n in free_n:
                match[id(n)] = o
                free_o.remove(o)
                free_n.remove(n)
        for o, n in list(zip(free_o, free_n)):
            match[id(n)] = o
    paired_old = {id(o) for o in match.values()}
    pairs = [(match[id(n)], n) for n in after if id(n) in match]
    added = [n for n in after if id(n) not in match]
    removed = [o for o in before if id(o) not in paired_old]
    return pairs, added, removed


def analyze_markdown(entry, before_src, after_src, out):
    """Heading-level deltas for one markdown file, into the docs section."""
    path = entry["path"]
    before = _md_sections(before_src)
    after = _md_sections(after_src)

    def add(text, line):
        out["docs"].append({"text": text, "path": path, "line": line})

    # A wholly new or deleted document is one fact, not one fact per
    # heading — the same reason Tests are counted rather than enumerated
    # (archive/codediff-enumerates-every-new-test.md).
    if not before and after:
        add("+ new document, %d section%s"
            % (len(after), "" if len(after) == 1 else "s"), 1)
        return
    if before and not after:
        add("- document emptied (%d section%s)"
            % (len(before), "" if len(before) == 1 else "s"), 1)
        return

    pairs, added, removed = _pair_sections(before, after)
    for sec in added:
        n = len(sec["body"])
        add("+ %s (new section%s)"
            % (sec["title"],
               ", %d line%s" % (n, "" if n == 1 else "s") if n else ""),
            sec["line"])
    for sec in removed:
        add("- %s (section removed)" % sec["title"], sec["line"])
    same = [i for i, (old, sec) in enumerate(pairs)
            if old["body"] == sec["body"] and old["code"] == sec["code"]]
    b_pos = {id(s): i for i, s in enumerate(before)}
    a_pos = {id(s): i for i, s in enumerate(after)}
    for i in _moved(same, lambda i: b_pos[id(pairs[i][0])],
                    lambda i: a_pos[id(pairs[i][1])],
                    lambda i, p: pairs[i][1]["group"].startswith(
                        pairs[p][1]["group"] + "/")):
        sec = pairs[i][1]
        add("~ %s (section moved)" % sec["title"], sec["line"])
    for old, sec in pairs:
        body_moved = old["body"] != sec["body"]
        code_moved = old["code"] != sec["code"]
        if not (body_moved or code_moved):
            continue
        what = []
        if code_moved:
            # Named first and named plainly: a changed fenced block is a
            # changed command, which is the one markdown edit that can
            # break a reader who copies it.
            what.append("fenced code changed")
        if body_moved:
            delta = len(sec["body"]) - len(old["body"])
            what.append("body changed" if not delta
                        else "body %+d line%s" % (delta,
                                                  "" if abs(delta) == 1
                                                  else "s"))
        add("~ %s (%s)" % (sec["title"], ", ".join(what)), sec["line"])


def _changed_line_counts(before_rev, after_rev):
    """{path: added + deleted}, mirroring changed_files' rev selection.

    Git's own accounting rather than a second diff of our own, so the
    share a summary reports about itself matches what any other tool
    would say about the same commit. Binary files (`-\\t-`) are omitted.
    """
    out = _git("diff", "--numstat", "-z", "-M", *_rev_args(before_rev,
                                                           after_rev))
    # With -z a rename row is `added\tdeleted\t` then old\0new\0, so it is
    # keyed by the new path. Without it the path field was
    # `old => new`, which matched no entry.
    counts = {}
    toks = out.split("\0")
    i = 0
    while i < len(toks) and toks[i]:
        parts = toks[i].split("\t")
        i += 1
        if len(parts) == 3 and parts[2] == "":
            path = toks[i + 1]
            i += 2
        else:
            path = parts[-1]
        if len(parts) < 3 or parts[0] == "-":
            continue
        try:
            counts[path] = int(parts[0]) + int(parts[1])
        except ValueError:
            continue
    return counts


def _rev_args(before_rev, after_rev):
    """The revision arguments of `git diff` for one target."""
    if after_rev == ":0":
        return ["--cached", before_rev]
    if after_rev:
        return [before_rev, after_rev]
    return [before_rev]


def _unanalyzed_note(unanalyzed, entries, counts, max_names=None):
    """The 'not analyzed' line, stated as a share of the whole change.

    A trailing parenthetical listing four filenames reads as a footnote;
    '4 of 6 files, 61% of changed lines' states the summary's own
    incompleteness, which is the thing the reader needs. `max_names` caps
    the list on reduced rungs: named in full, a diff of 3,000 assets or
    generated files kept the floor O(files) and the budget unreachable.
    """
    if not unanalyzed:
        return []
    total_lines = sum(counts.get(e["path"], 0) for e in entries)
    skipped_lines = sum(counts.get(p, 0) for p in unanalyzed)
    share = ""
    if total_lines and skipped_lines:
        share = ", %d%% of changed lines" % round(
            100.0 * skipped_lines / total_lines)
    names = ", ".join(unanalyzed)
    if max_names is not None and len(unanalyzed) > max_names:
        names = ", ".join(unanalyzed[:max_names]) + ", … (+%d more)" % (
            len(unanalyzed) - max_names)
    return ["", "%d of %d file%s%s not analyzed: %s"
            % (len(unanalyzed), len(entries),
               "" if len(entries) == 1 else "s", share, names)]


def _sig_line_count(lines, sym):
    """How many source lines the header spans (python multi-line defs)."""
    i = sym.line_start - 1
    depth = 0
    for j in range(i, min(i + 10, len(lines))):
        skel = _py_code(lines[j])[1]
        depth += skel.count("(") - skel.count(")")
        if depth <= 0 and skel.endswith(":"):
            return j - i + 1
    return 1


# ----------------------------------------------------------- risk flags ---

def load_config(root):
    cfg = {"keywords": list(DEFAULT_KEYWORDS),
           "large_delta": DEFAULT_LARGE_DELTA}
    path = os.path.join(root, CONFIG_NAME)
    if not os.path.isfile(path) or tomllib is None:
        return cfg
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise CodediffError("%s: %s" % (CONFIG_NAME, exc))
    risk = data.get("risk", {})
    if not isinstance(risk, dict):
        raise CodediffError("%s: [risk] must be a table" % CONFIG_NAME)
    if isinstance(risk.get("keywords"), list):
        cfg["keywords"] = [str(k).lower() for k in risk["keywords"]]
    if isinstance(risk.get("large_delta"), int):
        cfg["large_delta"] = risk["large_delta"]
    return cfg


def ensure_fresh(root, repoindex_cmd=None):
    """Run `repoindex update` so the tests table is never stale. Same
    resolution order as rq/testmap: flag, env, PATH, sibling checkout."""
    cmd = repoindex_cmd or os.environ.get("CODEDIFF_REPOINDEX_BIN") \
        or "repoindex"
    resolved = shutil.which(cmd)
    if resolved is not None:
        # Resolved path, not bare name: Windows PATH shims are .cmd files,
        # which CreateProcess won't resolve from a bare name.
        argv = [resolved, "--root", root, "update"]
    else:
        sibling = os.path.normpath(os.path.join(
            os.path.dirname(os.path.abspath(__file__)),
            "..", "repoindex", "repoindex.py"))
        if not os.path.isfile(sibling):
            return False
        argv = [sys.executable, sibling, "--root", root, "update"]
    # Pinned like every other capture (INVARIANTS.md): decoded with the
    # console default, a non-ASCII path in repoindex's output raised
    # UnicodeDecodeError here, inside a flag the caller never asked about.
    proc = subprocess.run(argv, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return proc.returncode == 0


_TEST_DIRS = {"tests", "test", "__tests__"}


def _is_test_path(path):
    base = os.path.basename(path)
    # `test/` (mocha, Maven's src/test) and `__tests__/` (jest's default)
    # hold tests whatever their files are called; only `tests/` counted,
    # so their suites were analyzed as source and flagged as untested.
    dirs = path.replace(os.sep, "/").split("/")[:-1]
    return (base.startswith("test_") or base.endswith("_test.py")
            or ".test." in base or ".spec." in base
            or base.endswith("_test.go")
            or any(d in _TEST_DIRS for d in dirs))


def risk_flags(out, entries, root, cfg, no_update, repoindex_cmd):
    """Deterministic, individually explainable flags. Each is one claim
    with its evidence; there is deliberately no aggregate grade."""
    flags = []
    notes = []
    changed_paths = [e["path"] for e in entries]
    all_names = changed_paths + [e["old"] for e in entries if e["old"]]

    hits = {}
    for kw in cfg["keywords"]:
        for p in sorted(set(all_names)):
            if kw in p.lower():
                hits.setdefault(kw, p)
                break
    for kw in sorted(hits):
        flags.append({"text": "sensitive path: '%s'" % kw,
                      "path": hits[kw], "line": 1})

    public = [e for sec in ("api", "removed") for e in out[sec]
              if e["public"]]
    if public:
        flags.append({"text": "public API surface touched (%d change%s)"
                      % (len(public), "" if len(public) == 1 else "s"),
                      "path": public[0]["path"], "line": public[0]["line"]})

    n_behavior = len(out["behavior"])
    if n_behavior >= cfg["large_delta"]:
        flags.append({"text": "large behavior delta (%d change%s, "
                      "threshold %d)" % (n_behavior,
                      "" if n_behavior == 1 else "s", cfg["large_delta"]),
                      "path": out["behavior"][0]["path"],
                      "line": out["behavior"][0]["line"]})

    source_changed = sorted({e["path"] for sec in ("api", "behavior",
                                                   "removed")
                             for e in out[sec]
                             if not _is_test_path(e["path"])})
    tests_changed = {p for p in changed_paths if _is_test_path(p)}
    if source_changed:
        db_path = os.path.join(root, DB_RELPATH)
        if os.path.exists(db_path):
            if not no_update:
                ensure_fresh(root, repoindex_cmd)
            # Percent-quoted: a `#` in the path (a `C#` project folder)
            # began the URI fragment, dropped `?mode=ro`, and sqlite created
            # an empty db beside the repo — then "no such table" escaped
            # as a traceback.
            uri = "file:%s?mode=ro" % quote(db_path.replace(os.sep, "/"))
            stale, uncovered = [], []
            try:
                conn = sqlite3.connect(uri, uri=True)
                try:
                    for src in source_changed:
                        rows = conn.execute(
                            "SELECT DISTINCT test_file FROM tests "
                            "WHERE target_file = ? ORDER BY test_file",
                            (src,)).fetchall()
                        covering = {r[0] for r in rows}
                        if not covering:
                            uncovered.append(src)
                        elif not covering & tests_changed:
                            stale.append(src)
                finally:
                    conn.close()
            except sqlite3.Error as exc:
                # An older or damaged index is a missing feature, not a
                # crash: same treatment as no index at all.
                notes.append("note: test-coverage flags unavailable "
                             "(%s: %s)" % (DB_RELPATH, exc))
                return flags, notes
            if stale:
                flags.append({"text": "matching tests not changed "
                              "(%d file%s)" % (len(stale),
                              "" if len(stale) == 1 else "s"),
                              "path": stale[0], "line": 1})
            if uncovered:
                flags.append({"text": "no known tests cover %d changed "
                              "file%s" % (len(uncovered),
                              "" if len(uncovered) == 1 else "s"),
                              "path": uncovered[0], "line": 1})
        else:
            notes.append("note: no .repoindex index; test-coverage flags "
                         "unavailable (run `repoindex build`)")
    return flags, notes


# -------------------------------------------------------------- render ---

def _render_section(lines, title, items, width, collapse=None,
                    strip_detail=False, head=None):
    if not items:
        return
    lines.append("")
    if collapse == "count":
        lines.append("%s: %d (collapsed for --max-tokens)"
                     % (title, len(items)))
        return
    lines.append(title)
    shown = items if head is None else items[:head]
    for e in shown:
        text = e["text"]
        if strip_detail and "  " in text:
            text = text.split("  ")[0]
        ref = "%s:%d" % (e["path"], e["line"])
        lines.append("  %-*s  %s" % (width, text, ref))
    if len(shown) < len(items):
        lines.append("  (… %d more)" % (len(items) - len(shown)))


def render(label, entries, out, flags, notes, unanalyzed, counts, budget):
    def build(mech_count=False, strip_detail=False, counts_only=False,
              reduced=None, head=None):
        lines = ["codediff: %s (%d file%s)" % (label, len(entries),
                 "" if len(entries) == 1 else "s")]
        width = max((len(e["text"]) for sec in SECTION_ORDER
                     for e in out[sec]), default=0)
        if strip_detail:
            width = min(width, 40)
        for sec in SECTION_ORDER:
            collapse = None
            if counts_only or (mech_count and sec == "mechanical"):
                collapse = "count"
            _render_section(lines, SECTION_TITLES[sec], out[sec], width,
                            collapse=collapse,
                            strip_detail=strip_detail and sec == "behavior",
                            head=head)
        lines += _unanalyzed_note(unanalyzed, entries, counts,
                                  max_names=5 if reduced else None)
        lines.append("")
        if flags:
            lines.append("Risk flags (%d)" % len(flags))
            fwidth = max(len(f["text"]) for f in flags)
            for f in flags:
                lines.append("  %-*s  %s:%d" % (fwidth, f["text"],
                                                f["path"], f["line"]))
        else:
            lines.append("Risk flags: none")
        for n in notes:
            lines.append(n)
        if reduced:
            lines.append("(reduced for --max-tokens: %s)" % reduced)
        return lines

    def headed():
        # The largest per-section head that fits. Without this rung a
        # large diff went from every entry straight to bare counts, using
        # ~3% of the budget and giving no path:line at all.
        def at(k):
            return build(mech_count=True, strip_detail=True, head=k,
                         reduced="first %d entr%s per section"
                         % (k, "y" if k == 1 else "ies"))
        lo, hi, best = 1, max(len(out[s]) for s in SECTION_ORDER), None
        while lo <= hi:
            mid = (lo + hi) // 2
            lines = at(mid)
            if _est(lines) <= budget:
                best, lo = lines, mid + 1
            else:
                hi = mid - 1
        return best or at(1)

    return fit([
        lambda: build(),
        lambda: build(mech_count=True,
                      reduced="mechanical collapsed to a count"),
        lambda: build(mech_count=True, strip_detail=True,
                      reduced="behavior details dropped"),
        headed,
        lambda: build(counts_only=True,
                      reduced="per-section counts only"),
    ], budget)


def to_json(label, entries, out, flags, notes, unanalyzed, counts):
    doc = {"target": label, "files": len(entries)}
    for sec in SECTION_ORDER:
        doc[sec] = [{"text": e["text"], "path": e["path"],
                     "line": e["line"]} for e in out[sec]]
    doc["risk_flags"] = [{"text": f["text"], "path": f["path"],
                          "line": f["line"]} for f in flags]
    doc["unanalyzed"] = unanalyzed
    # The narrator needs the summary's incompleteness as a number, not as
    # a list it would have to weigh for itself.
    total = sum(counts.get(e["path"], 0) for e in entries)
    skipped = sum(counts.get(p, 0) for p in unanalyzed)
    doc["unanalyzed_share"] = {
        "files": len(unanalyzed), "total_files": len(entries),
        "changed_lines": skipped, "total_changed_lines": total,
        "percent_of_changed_lines": (round(100.0 * skipped / total)
                                     if total else 0)}
    doc["notes"] = notes
    return json.dumps(doc, indent=1, sort_keys=True)


# ------------------------------------------------------------------ CLI ---

def main(argv=None):
    try:  # error text carries the same non-ASCII punctuation as output;
        # a cp1252 console default turns it into invalid UTF-8 bytes
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    parser = argparse.ArgumentParser(
        prog="codediff",
        description="semantic summary of a git diff: API / behavior / "
                    "removed / mechanical, plus explainable risk flags")
    parser.add_argument("target", nargs="?", metavar="REF|A..B",
                        help="revision or range (default: worktree vs HEAD)")
    parser.add_argument("--staged", action="store_true",
                        help="diff the index against HEAD")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="structured output for tooling (always full; "
                             "--max-tokens applies to text output)")
    parser.add_argument("--max-tokens", type=int, metavar="N",
                        default=DEFAULT_MAX_TOKENS,
                        help="cap output at roughly N tokens (bytes/4) "
                             "(default: %d, 0 = unbounded; --json is "
                             "always full)" % DEFAULT_MAX_TOKENS)
    parser.add_argument("--no-update", action="store_true",
                        help="skip the implicit `repoindex update` before "
                             "the test-coverage flag")
    parser.add_argument("--repoindex", metavar="CMD", default=None,
                        help="repoindex binary for the implicit update "
                             "(default: PATH or the sibling checkout; env "
                             "CODEDIFF_REPOINDEX_BIN)")
    parser.add_argument("--repoindex-lib", metavar="DIR", default=None,
                        help="directory containing the repoindex package "
                             "(default: installed, env CODEDIFF_REPOINDEX, "
                             "or the sibling checkout)")
    parser.add_argument("--version", action="version",
                        version="codediff %s" % __version__)
    args = parser.parse_args(argv)

    try:
        try:
            root = _git("rev-parse", "--show-toplevel").strip()
        except CodediffError as exc:
            raise CodediffError(str(exc) + _ceiling_hint())
        extract, detect_language = _load_extract(args.repoindex_lib)
        before_rev, after_rev, label = resolve_target(args.target,
                                                      args.staged)
        entries = changed_files(before_rev, after_rev)
        if not entries:
            print("no changes (%s)" % label)
            return 0

        out = {sec: [] for sec in SECTION_ORDER}
        unanalyzed = []
        # Untracked files never appear in numstat, so their lines would be
        # missing from both halves of the share and quietly flatter it.
        sizes = {}
        specs = []
        for entry in entries:
            if entry["status"] != "A":
                specs.append(_blob_spec(before_rev,
                                        entry["old"] or entry["path"]))
            if entry["status"] != "D" and after_rev is not None:
                specs.append(_blob_spec(after_rev, entry["path"]))
        blobs = _read_blobs(specs)
        for entry in entries:
            before_path = entry["old"] or entry["path"]
            before_src = ("" if entry["status"] == "A"
                          else _content(before_rev, before_path, root, blobs))
            after_src = ("" if entry["status"] == "D"
                         else _content(after_rev, entry["path"], root, blobs))
            sizes[entry["path"]] = (len(_split_lines(after_src))
                                    or len(_split_lines(before_src)))
            lang = detect_language(entry["path"]) or \
                detect_language(before_path)
            if "\0" in before_src or "\0" in after_src:
                unanalyzed.append(entry["path"])
                continue
            n_before = sum(len(v) for v in out.values())
            if lang is None:
                # Markdown gets a structural pass instead of a symbol one.
                if _is_markdown(entry["path"]):
                    analyze_markdown(entry, before_src, after_src, out)
                    _never_silent(entry, out, n_before, None)
                else:
                    unanalyzed.append(entry["path"])
                continue
            analyze_file(entry, before_src, after_src, extract, lang, out)
            _never_silent(entry, out, n_before, lang)
        for sec in SECTION_ORDER:
            out[sec].sort(key=lambda e: (e["path"], e["line"], e["text"]))

        counts = _changed_line_counts(before_rev, after_rev)
        for entry in entries:
            if entry.get("untracked") and entry["path"] in sizes:
                counts.setdefault(entry["path"], sizes[entry["path"]])
        cfg = load_config(root)
        flags, notes = risk_flags(out, entries, root, cfg,
                                  args.no_update, args.repoindex)

        if args.as_json:
            text = to_json(label, entries, out, flags, notes,
                           unanalyzed, counts)
        else:
            text = "\n".join(render(label, entries, out, flags, notes,
                                    unanalyzed, counts,
                                    max(0, args.max_tokens)))
    except CodediffError as exc:
        print("codediff: %s" % exc, file=sys.stderr)
        return 2

    try:  # echo file content byte-faithfully, not via a cp1252 console default
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
