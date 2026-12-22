#!/usr/bin/env python3
"""xread — targeted code excerpt reader.

Prints just the relevant parts of a file instead of the whole thing:

    xread FILE --symbol NAME        full body of a function/class/method
                                    (nested names like ClassName.method),
                                    or a module-level constant with its
                                    full right-hand side; on markdown
                                    files, a heading's section
    xread FILE --lines A-B          a line range; --scope expands it to the
                                    enclosing function/class
    xread FILE --query "text"       the top keyword-scoring blocks
    xread FILE --headings           outline of one file: markdown headings,
                                    or the symbols of a code file with their
                                    spans (the names --symbol takes)
    xread FILE                      no mode given: defaults to --headings,
                                    the cheap first look at a file whose
                                    symbol names you don't know yet

Every excerpt starts with a citable `== path:start-end ==` header; elision
markers appear between non-adjacent excerpts. All modes accept multiple
files and `--max-tokens N`, degrading by dropping whole blocks (lowest
score first) and trimming at blank-line boundaries — never mid-statement.

Parsing is stateless per invocation, stdlib only: Python via `ast` (exact
spans), JS/TS via a brace-tracking line scanner (heuristic: declarations
must open their brace on the same line), markdown via heading scan, Prisma
schemas via a flat block scanner (model/enum/type/view/generator/
datasource).
"""

import argparse
import os
import re
import sys

__version__ = "0.8.3"

PY_EXTS = {".py", ".pyi"}
TS_EXTS = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"}
RUST_EXTS = {".rs"}
MD_EXTS = {".md", ".markdown"}
PRISMA_EXTS = {".prisma"}

WINDOW = 20        # query-mode block size for lines outside any symbol
DEFAULT_TOP = 3    # query-mode blocks returned
# ADR-005: the token cap is on by default. An excerpt tool that can still
# emit a whole large symbol unasked is only excerpting by luck; 0 restores
# unbounded output for the rare case that wants it.
DEFAULT_MAX_TOKENS = 2000
ADJACENT_MAX = 20  # query-mode: max lines of a preceding sibling section
                   # pulled in when a match starts at a markdown heading


class XreadError(Exception):
    pass


def _tokens_of(lines):
    return sum(len(line) + 1 for line in lines) // 4


# ----------------------------------------------------------- python parser
# A symbol is {"name", "qual", "kind", "start", "end", "top"} with
# 1-indexed inclusive line spans.

def _extend_comments(lines, start, prefixes):
    while start > 1:
        above = lines[start - 2].strip()
        if any(above.startswith(p) for p in prefixes) and above:
            start -= 1
        else:
            break
    return start


def _assigned_names(target):
    """Names bound by an assignment target, unpacking tuples and lists.

    `A, B = 1, 2` binds both, so both should be findable; attribute and
    subscript targets (`obj.x = 1`, `d["k"] = 1`) bind no new module-level
    name and are skipped.
    """
    import ast
    if isinstance(target, ast.Name):
        return [target.id]
    if isinstance(target, (ast.Tuple, ast.List)):
        names = []
        for elt in target.elts:
            names.extend(_assigned_names(elt))
        return names
    return []


def _py_blocks(ast):
    """Statement types whose bodies still define names in the enclosing
    scope: `if sys.platform ...: def f()`, `try: import x / except
    ImportError: def x()`, `HAS_X = True/False` fallbacks."""
    names = ("If", "Try", "TryStar", "ExceptHandler", "With", "AsyncWith")
    return tuple(getattr(ast, n) for n in names if hasattr(ast, n))


def parse_python(source, lines):
    import ast
    symbols = []
    blocks = _py_blocks(ast)

    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, blocks):
                # A definition guarded by a condition is still the file's
                # definition; skipping these made `--symbol` report "not
                # found" for every platform- or import-conditional name.
                visit(child, prefix)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                    ast.ClassDef)):
                start = child.lineno
                if child.decorator_list:
                    start = min(start, child.decorator_list[0].lineno)
                start = _extend_comments(lines, start, ("#",))
                kind = ("class" if isinstance(child, ast.ClassDef)
                        else "function")
                qual = prefix + child.name
                symbols.append({"name": child.name, "qual": qual,
                                "kind": kind, "start": start,
                                "end": child.end_lineno,
                                "top": prefix == ""})
                visit(child, qual + ".")
            elif prefix == "" and isinstance(child, (ast.Assign,
                                                     ast.AnnAssign)):
                # Module-level bindings are the configuration surface of a
                # file — rule regexes, tunables, extension sets — and the
                # names an agent arrives with from a traceback or a grep
                # hit. Without them `--symbol NAME` fails on exactly the
                # lookup it should be cheapest at. Top-level only: names
                # bound inside a function are locals, not API, and would
                # bury the outline. See docs/known-issues/
                # xread-symbol-misses-module-level-constants.md.
                targets = ([child.target] if isinstance(child, ast.AnnAssign)
                           else child.targets)
                for tgt in targets:
                    for name in _assigned_names(tgt):
                        start = _extend_comments(lines, child.lineno, ("#",))
                        symbols.append({"name": name, "qual": name,
                                        "kind": "constant", "start": start,
                                        "end": child.end_lineno,
                                        "top": True})

    try:
        visit(ast.parse(source), "")
    except SyntaxError as exc:
        # load() prefixes the path; ast's own "(<unknown>, line N)" named none.
        raise XreadError("python parse error (line %s): %s"
                         % (exc.lineno, exc.msg))
    return symbols


# ------------------------------------------------------------ js/ts parser
# Heuristic line scanner: strings and comments are stripped, braces are
# counted, and a declaration's span ends when depth returns to the depth it
# opened at. Declarations must open their brace on the same line (K&R
# style); one-liners close on their own line naturally.

_TS_DECLS = (
    ("class", re.compile(
        r"^(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:abstract\s+)?"
        r"class\s+(?!(?:extends|implements)\b)([A-Za-z_$][\w$]*)")),
    ("interface", re.compile(
        r"^(?:export\s+)?(?:declare\s+)?interface\s+([A-Za-z_$][\w$]*)")),
    ("enum", re.compile(
        r"^(?:export\s+)?(?:declare\s+)?(?:const\s+)?"
        r"enum\s+([A-Za-z_$][\w$]*)")),
    ("function", re.compile(
        r"^(?:export\s+)?(?:default\s+)?(?:declare\s+)?(?:async\s+)?"
        r"function\s*\*?\s*([A-Za-z_$][\w$]*)")),
    ("function", re.compile(
        r"^(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)"
        r"[^=;]*=\s*(?:async\b[^=;]*)?(?:\([^)]*\)?|[A-Za-z_$][\w$]*)"
        r"\s*(?::[^=]*)?=>")),
    ("function", re.compile(
        r"^(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)"
        r"\s*=\s*(?:async\s+)?function\b")),
    ("type", re.compile(
        r"^(?:export\s+)?type\s+([A-Za-z_$][\w$]*)\s*=")),
    # Anonymous default exports: the empty group names them `default`,
    # the name `import x from` binds and the one an agent would ask for.
    ("function", re.compile(
        r"^export\s+default\s+(?:async\s+)?function\s*\*?\s*()(?=[(<])")),
    ("class", re.compile(
        r"^export\s+default\s+(?:abstract\s+)?class()\s*(?:\{|extends\b)")),
)
# Module-level `const X = ...` that is not a function: a config object, a
# lookup table, `new Set([...])`, `cache(async () => ...)`. Matched only at
# depth 0 outside every symbol, so locals inside a body are not symbols.
_TS_CONST = re.compile(
    r"^(?:export\s+)?(?:declare\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)")

_TS_METHOD = re.compile(
    r"^(?:(?:public|private|protected|static|readonly|async|override|get|set)"
    r"\s+|\*\s*)*(#?[A-Za-z_$][\w$]*)\s*(?:<[^>]*>)?\s*\(")
_TS_FIELD_FN = re.compile(
    r"^(?:(?:public|private|protected|static|readonly)\s+)*"
    r"(#?[A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?\([^)]*\)?[^;]*=>")
_TS_KEYWORDS = {"if", "for", "while", "switch", "catch", "return", "new",
                "function", "typeof", "delete", "void", "do", "else",
                "throw", "await", "yield", "super", "this"}


# A `/` starts a regex literal, not a division, where an operand is expected:
# at the start of the line, after an operator or opening bracket, or after a
# keyword such as `return`. `)`, `]`, `}`, identifiers and numbers precede a
# division. `<` and `>` are left out so JSX closing tags (`</a>`) stay code.
_TS_REGEX_PREV = set("(,=:[!&|?{};+-*%~^")
_TS_REGEX_KEYWORDS = re.compile(
    r"(?:^|[^\w$])(?:return|typeof|case|do|else|in|of|void|yield|await|"
    r"delete|throw|new|instanceof)\s*$")


def _regex_can_start(out):
    prev = "".join(out).rstrip()
    return (not prev or prev[-1] in _TS_REGEX_PREV
            or bool(_TS_REGEX_KEYWORDS.search(prev)))


def _regex_end(line, i):
    """Index just past the regex literal (and flags) opening at line[i].

    -1 when the line has no closing `/`: a regex cannot span lines, so the
    `/` was a division after all. A `/` inside a `[...]` class does not
    close the literal (`/[/]/`).
    """
    j, n, in_class = i + 1, len(line), False
    while j < n:
        c = line[j]
        if c == "\\":
            j += 2
            continue
        if c == "[":
            in_class = True
        elif c == "]":
            in_class = False
        elif c == "/" and not in_class:
            j += 1
            while j < n and (line[j].isalnum() or line[j] in "_$"):
                j += 1
            return j
        j += 1
    return -1


def _strip_ts_noise(line, state):
    """Remove strings and comments so brace counting sees only code."""
    out = []
    lit = False  # the last token was a literal: a `/` after it divides
    i, n = 0, len(line)
    while i < n:
        if state["comment"]:
            end = line.find("*/", i)
            if end == -1:
                return "".join(out)
            state["comment"] = False
            i = end + 2
            continue
        ch = line[i]
        if ch == "/" and i + 1 < n and line[i + 1] == "/":
            break
        if ch == "/" and i + 1 < n and line[i + 1] == "*":
            state["comment"] = True
            i += 2
            continue
        if ch == "/" and not lit and _regex_can_start(out):
            end = _regex_end(line, i)
            if end != -1:  # no closing `/` on the line: it was division
                i = end
                lit = True
                continue
        if ch in "'\"`":
            quote, j = ch, i + 1
            while j < n:
                if line[j] == "\\":
                    j += 2
                    continue
                if line[j] == quote:
                    break
                j += 1
            if j >= n and quote == "`":
                state["template"] = not state["template"]
            i = j + 1
            lit = True
            continue
        out.append(ch)
        if not ch.isspace():
            lit = False
        i += 1
    return "".join(out)


def _template_close(line):
    """Index of the backtick closing a template literal, or -1."""
    i = 0
    while i < len(line):
        if line[i] == "\\":
            i += 2
            continue
        if line[i] == "`":
            return i
        i += 1
    return -1


def parse_ts(source, lines):
    symbols = []
    stack = []  # open symbols: [(symbol, close_depth, close_pdepth)]
    depth = 0
    pdepth = 0  # ( and [ depth: what a multi-line array literal opens
    state = {"comment": False, "template": False}

    for i, raw in enumerate(lines, 1):
        if state["template"]:  # inside a multi-line template literal
            close = _template_close(raw)
            if close == -1:
                continue
            state["template"] = False
            # Code after the closing backtick still counts: skipping the
            # whole line lost the `{` of `` `).then(() => { `` and ended the
            # enclosing function's span early.
            raw = raw[close + 1:]
        code = _strip_ts_noise(raw, state).strip()

        decl = None
        in_class = (stack and stack[-1][0]["kind"] in ("class", "interface")
                    and depth == stack[-1][1] + 1)
        if in_class and "{" in code:
            m = _TS_METHOD.match(code) or _TS_FIELD_FN.match(code)
            if m and m.group(1) not in _TS_KEYWORDS:
                decl = ("method", m.group(1))
        if decl is None:
            for kind, rx in _TS_DECLS:
                m = rx.match(code)
                if m:
                    decl = (kind, m.group(1) or "default")
                    break
        if decl is None and not stack and depth == 0 and pdepth == 0:
            m = _TS_CONST.match(code)
            if m:
                decl = ("constant", m.group(1))

        if decl:
            kind, name = decl
            start = _extend_comments(lines, i, ("//", "*", "/*"))
            qual = ".".join(s["name"] for s, _, _ in stack) or ""
            qual = (qual + "." if qual else "") + name
            sym = {"name": name, "qual": qual, "kind": kind, "start": start,
                   "end": i, "top": not stack}
            symbols.append(sym)
            stack.append((sym, depth, pdepth))

        depth += code.count("{") - code.count("}")
        pdepth += (code.count("(") + code.count("[")
                   - code.count(")") - code.count("]"))
        # A constant also waits for its brackets: `= [` on one line and
        # `];` ten lines on has no brace to close.
        while stack and depth <= stack[-1][1] and (
                stack[-1][0]["kind"] != "constant"
                or pdepth <= stack[-1][2]):
            sym, _, _ = stack.pop()
            sym["end"] = i
    for sym, _, _ in stack:  # unterminated (parse imperfection): close at EOF
        sym["end"] = len(lines)
    return symbols


# -------------------------------------------------------------- rust parser
# Brace-counting like parse_ts, with Rust's own noise: nested block comments,
# raw strings, char literals (`'x'`) that must not be mistaken for lifetimes
# (`'a`), and items that end at `;` instead of a brace (unit/tuple structs,
# consts, trait method signatures, `mod x;`).

_RS_CHAR = re.compile(r"'(?:\\[^']*|[^\\'])'")
_RS_RAW = re.compile(r'b?r(#*)"')
_RS_DECL = re.compile(
    r'^(?:pub(?:\([^)]*\))?\s+)?'
    r'(?:(?:default|const|async|unsafe|extern(?:\s*"")?)\s+)*'
    r'(fn|struct|enum|trait|union|mod|type|static|const|macro_rules!)\s*(\w+)')
_RS_IMPL = re.compile(r"^(?:unsafe\s+)?impl\b\s*(.*)$")
_RS_CONTAINERS = {"impl", "trait", "mod"}


def _strip_rs_noise(line, state):
    """Remove strings, chars and comments so brace counting sees only code."""
    out = []
    i, n = 0, len(line)
    while i < n:
        if state["comment"]:
            if line.startswith("*/", i):
                state["comment"] -= 1
                i += 2
            elif line.startswith("/*", i):
                state["comment"] += 1
                i += 2
            else:
                i += 1
            continue
        if state["raw"] is not None:
            end = line.find('"' + state["raw"], i)
            if end == -1:
                return "".join(out)
            i = end + 1 + len(state["raw"])
            state["raw"] = None
            continue
        if state["str"]:
            j = i
            while j < n and line[j] != '"':
                j += 2 if line[j] == "\\" else 1
            if j >= n:
                return "".join(out)
            state["str"] = False
            i = j + 1
            continue
        if line.startswith("//", i):
            break
        if line.startswith("/*", i):
            state["comment"] = 1
            i += 2
            continue
        ch = line[i]
        prev = line[i - 1] if i else " "
        if ch in "rb" and not (prev.isalnum() or prev == "_"):
            m = _RS_RAW.match(line, i)
            if m:
                state["raw"] = m.group(1)
                i = m.end()
                continue
        if ch == '"':
            state["str"] = True
            i += 1
            continue
        if ch == "'":
            m = _RS_CHAR.match(line, i)
            if m:
                i = m.end()
                continue
        out.append(ch)
        i += 1
    return "".join(out)


def _rs_impl_name(rest):
    """`<T> Trait<T> for Foo<T> where ..` -> Foo; `Foo<T>` -> Foo."""
    rest = rest.strip()
    if rest.startswith("<"):
        depth = 0
        for k, ch in enumerate(rest):
            depth += (ch == "<") - (ch == ">")
            if depth == 0:
                rest = rest[k + 1:].strip()
                break
    if " for " in rest:
        rest = rest.split(" for ", 1)[1]
    m = re.match(r"[&\s]*(?:mut\s+|dyn\s+)?([\w:]+)", rest)
    return m.group(1).split("::")[-1] if m else None


def parse_rust(source, lines):
    symbols = []
    stack = []  # open items: [sym, depth_before, pdepth_before, seen_brace]
    depth = pdepth = 0
    state = {"comment": 0, "raw": None, "str": False}

    for i, raw in enumerate(lines, 1):
        code = _strip_rs_noise(raw, state).strip()

        decl = None
        # Only file scope and the bodies of impl/trait/mod are declaration
        # sites; items nested in a fn body are noise.
        at_site = (not stack) if depth == 0 else (
            stack and stack[-1][0]["kind"] in _RS_CONTAINERS
            and depth == stack[-1][1] + 1)
        if at_site:
            m = _RS_IMPL.match(code)
            if m:
                name = _rs_impl_name(m.group(1))
                if name:
                    decl = ("impl", name)
            else:
                m = _RS_DECL.match(code)
                if m:
                    kind, name = m.group(1), m.group(2)
                    if kind == "macro_rules!":
                        kind = "macro"
                    elif kind == "fn" and stack and stack[-1][0]["kind"] in (
                            "impl", "trait"):
                        kind = "method"
                    decl = (kind, name)

        if decl:
            kind, name = decl
            start = _extend_comments(lines, i, ("//", "#[", "/*", "* ", "*/"))
            qual = ".".join(s["name"] for s, _, _, _ in stack)
            qual = (qual + "." if qual else "") + name
            sym = {"name": name, "qual": qual, "kind": kind, "start": start,
                   "end": i, "top": not stack}
            symbols.append(sym)
            stack.append([sym, depth, pdepth, False])

        depth += code.count("{") - code.count("}")
        pdepth += (code.count("(") + code.count("[")
                   - code.count(")") - code.count("]"))
        if stack and "{" in code:
            stack[-1][3] = True
        while stack:
            sym, d0, p0, seen = stack[-1]
            if depth <= d0 and pdepth <= p0 and (seen or code.endswith(";")):
                sym["end"] = i
                stack.pop()
            else:
                break
    for entry in stack:  # unterminated (parse imperfection): close at EOF
        entry[0]["end"] = len(lines)
    return symbols


# ---------------------------------------------------------- markdown parser

# The closing `#` run is optional syntax (CommonMark 4.2), not part of the
# name: `## Usage ##` is `Usage`, as codediff's _MD_HEADING_RE already reads
# it. A `#` with no space before it (`# C#`) stays.
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.+?)(?:\s+#+)?\s*$")
_MD_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")


_MD_COMMENT_OPEN = re.compile(r"^ {0,3}<!--")
_MD_SETEXT = re.compile(r"^ {0,3}(=+|-+)\s*$")
# A line that cannot be the text of a setext heading: blank, indented code,
# a list item, a quote, a table row, an HTML line, or an ATX heading.
_MD_NOT_PARA = re.compile(r"^(?:\s*$| {4}|\t|\s*(?:[-*+>|<#]|\d+[.)])(?:\s|$))")


def _front_matter_end(lines):
    """Last line (1-based) of a YAML `---` / TOML `+++` front matter, or 0."""
    if not lines or lines[0].strip() not in ("---", "+++"):
        return 0
    closers = ("---", "...") if lines[0].strip() == "---" else ("+++",)
    for i, line in enumerate(lines[1:], 2):
        if line.strip() in closers:
            return i
    return 0  # unclosed: a thematic break, not front matter


def parse_markdown(source, lines):
    headings = []
    fence = None  # (char, length) of the open fence
    # Front matter is YAML/TOML, and an HTML comment is hidden text: a `#`
    # line in either is a comment or commented-out text, not a heading.
    skip_to = _front_matter_end(lines)
    in_comment = False
    prev_para = None  # (line number, text) of a line a setext rule can underline
    for i, line in enumerate(lines, 1):
        para, prev_para = prev_para, None
        if i <= skip_to:
            continue
        if in_comment:
            in_comment = "-->" not in line
            continue
        if fence is None and _MD_COMMENT_OPEN.match(line):
            in_comment = "-->" not in line[line.find("<!--") + 4:]
            continue
        m = _MD_FENCE.match(line)
        if m:
            run = m.group(1)
            if fence is None:
                fence = (run[0], len(run))
                continue
            # CommonMark: only a fence of the same character, at least as
            # long, with nothing after it closes the block. Toggling on any
            # fence let a ```` block that *shows* a ``` block close early,
            # and the `# lines` inside it became headings.
            if (run[0] == fence[0] and len(run) >= fence[1]
                    and not m.group(2).strip()):
                fence = None
                continue
        if fence is not None:
            continue
        m = _MD_HEADING.match(line)
        if m:
            headings.append({"name": m.group(2), "qual": m.group(2),
                             "kind": "h%d" % len(m.group(1)),
                             "level": len(m.group(1)),
                             "start": i, "end": len(lines), "top": True})
            continue
        # Setext: `Title` over `===` (h1) or `---` (h2). After a blank line
        # `---` is a thematic break, which `para` being None rules out.
        m = _MD_SETEXT.match(line)
        if m and para:
            name = para[1].strip()
            level = 1 if m.group(1)[0] == "=" else 2
            headings.append({"name": name, "qual": name, "kind": "h%d" % level,
                             "level": level, "start": para[0],
                             "end": len(lines), "top": True})
            continue
        if not _MD_NOT_PARA.match(line):
            prev_para = (i, line)
    for idx, h in enumerate(headings):  # section ends before the next
        for nxt in headings[idx + 1:]:  # heading at the same level or higher
            if nxt["level"] <= h["level"]:
                h["end"] = nxt["start"] - 1
                break
    return headings


# ------------------------------------------------------------ prisma parser
# Prisma schemas are flat block declarations: `model X { ... }` with no
# nesting, `//` comments, `"` strings (which may themselves contain `//`,
# e.g. datasource URLs — strip strings before comments).

_PRISMA_BLOCK = re.compile(
    r"^\s*(model|enum|type|view|generator|datasource)\s+(\w+)\s*\{")
_PRISMA_STRING = re.compile(r'"[^"]*"')


def parse_prisma(source, lines):
    symbols = []
    open_sym = None
    depth = 0
    for i, raw in enumerate(lines, 1):
        code = _PRISMA_STRING.sub('""', raw).split("//", 1)[0]
        if open_sym is None:
            m = _PRISMA_BLOCK.match(code)
            if m:
                start = _extend_comments(lines, i, ("//",))
                open_sym = {"name": m.group(2), "qual": m.group(2),
                            "kind": m.group(1), "start": start,
                            "end": i, "top": True}
                symbols.append(open_sym)
        if open_sym is not None:
            depth += code.count("{") - code.count("}")
            if depth <= 0:
                open_sym["end"] = i
                open_sym = None
                depth = 0
    if open_sym is not None:  # unterminated block: close at EOF
        open_sym["end"] = len(lines)
    return symbols


# ------------------------------------------------------------------ files

def parser_for(path):
    ext = os.path.splitext(path)[1].lower()
    if ext in PY_EXTS:
        return parse_python
    if ext in TS_EXTS:
        return parse_ts
    if ext in RUST_EXTS:
        return parse_rust
    if ext in MD_EXTS:
        return parse_markdown
    if ext in PRISMA_EXTS:
        return parse_prisma
    return None


def load(paths, problems=None):
    """Return [(path, lines, symbols|None)] in argument order.

    With a `problems` dict, a file that does not parse gets no symbols and
    its error is recorded under its path, so one bad file no longer ends a
    call that the other files can answer. Without one, the error raises.
    """
    files = []
    for path in paths:
        if os.path.isdir(path):
            # Windows reports opening a directory as "Permission denied",
            # which sends the caller after an access problem that isn't one.
            raise XreadError("%s: is a directory (xread reads files; "
                             "repomap outlines a directory)" % path)
        try:
            # utf-8-sig: identical to utf-8 without a byte-order mark, and
            # with one, ast.parse no longer fails on U+FEFF and a JS
            # declaration on line 1 no longer hides behind it.
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError as exc:
            raise XreadError("%s: %s" % (path, exc.strerror or exc))
        if b"\0" in data[:8192]:
            # The NUL sniff structo uses: decoding a .pyc or an image with
            # errors="replace" served U+FFFD junk into context.
            raise XreadError("%s looks binary; no text to show" % path)
        bad_utf8 = None  # line of the first undecodable byte
        try:
            source = data.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            bad_utf8 = data[:exc.start].count(b"\n") + 1
            source = data.decode("utf-8-sig", errors="replace")
        source = _NEWLINE.sub("\n", source)  # as text-mode open() did
        lines = split_lines(source)
        parse = parser_for(path)
        try:
            symbols = parse(source, lines) if parse else None
        except XreadError as exc:
            if bad_utf8 is not None:
                # The parser saw the U+FFFD that decoding put there, not
                # anything in the file: name the real cause instead.
                exc = "python parse error (line %d): not valid UTF-8" % bad_utf8
            if problems is None:
                raise XreadError("%s: %s" % (path, exc))
            problems[path] = str(exc)
            symbols = []
        files.append((path, lines, symbols))
    return files


_NEWLINE = re.compile(r"\r\n|\r|\n")


def split_lines(source):
    """Lines numbered the way ast, git and editors number them.

    str.splitlines() also breaks on \\f, \\v, \\x1c-\\x1e, \\x85 and
    U+2028/U+2029, so after a form-feed page break every excerpt was one
    line off from the ast line numbers in its own header.
    """
    lines = _NEWLINE.split(source)
    if lines and lines[-1] == "":
        lines.pop()
    return lines


# ------------------------------------------------------------------ modes
# Every mode resolves to regions {file_index, path, start, end, score}.

def _region(idx, path, start, end, score):
    return {"file_index": idx, "path": path, "start": start, "end": end,
            "score": score}


def resolve_symbols(files, names, misses=None):
    """Regions for every name. With a `misses` list, a name that is not
    found (or is ambiguous) is reported there instead of raising, so one
    typo no longer discards the names that did resolve."""
    regions = []
    for name in names:
        exact, loose = [], []
        for idx, (path, lines, symbols) in enumerate(files):
            for s in symbols or ():
                if s["qual"] == name:
                    exact.append((idx, path, s))
                elif s["qual"].endswith("." + name) or s["name"] == name:
                    loose.append((idx, path, s))
        matches = exact or loose
        problem = None
        if not matches:
            problem = "symbol not found: %s" % name
        elif not exact and len(loose) > 1:
            cands = "\n".join("  %s  %s:%d" % (s["qual"], path, s["start"])
                              for idx, path, s in loose)
            problem = "ambiguous symbol %s; candidates:\n%s" % (name, cands)
        if problem:
            if misses is None:
                raise XreadError(problem)
            misses.append(problem)
            continue
        for idx, path, s in matches:
            regions.append(_region(idx, path, s["start"], s["end"], 1e9))
    return regions


def resolve_lines(files, spec, scope):
    m = re.match(r"^(\d+)(?:-(\d+))?$", spec)
    if not m:
        raise XreadError("bad --lines %r (expected A-B)" % spec)
    a = int(m.group(1))
    b = int(m.group(2)) if m.group(2) else a
    if b < a:
        a, b = b, a
    # Lines are 1-based; `0-3` printed a header over an empty slice. The
    # intent is unambiguous, so serve it rather than spend a round-trip.
    a, b = max(a, 1), max(b, 1)
    regions = []
    for idx, (path, lines, symbols) in enumerate(files):
        if a > len(lines):
            raise XreadError("%s: --lines %s starts past end of file (%d "
                             "lines)" % (path, spec, len(lines)))
        start, end = a, min(b, len(lines))
        if scope and symbols:
            enclosing = [s for s in symbols
                         if s["start"] <= start and s["end"] >= end]
            if enclosing:
                best = min(enclosing, key=lambda s: s["end"] - s["start"])
                start, end = best["start"], best["end"]
        regions.append(_region(idx, path, start, end, 1e9))
    return regions


def _query_blocks(idx, path, lines, symbols):
    """Top-level symbol spans, plus fixed windows over the gaps."""
    blocks = []
    covered_to = 0
    tops = sorted((s for s in (symbols or ()) if s["top"]),
                  key=lambda s: s["start"])
    for j, s in enumerate(tops):
        if s["start"] > covered_to + 1:
            for w in range(covered_to + 1, s["start"], WINDOW):
                blocks.append((w, min(w + WINDOW - 1, s["start"] - 1)))
        end = s["end"]
        if j + 1 < len(tops):
            # Markdown sections nest: an H1's span runs to the next H1 or
            # EOF, containing every subsection. Clamp each block at the
            # next heading so blocks tile the file and a parent section's
            # body can't outscore (and swallow) the specific subsection a
            # query is aimed at (known-issue
            # xread-query-returns-whole-markdown-file). Code symbols are
            # non-overlapping, so this is a no-op for them.
            end = min(end, tops[j + 1]["start"] - 1)
        blocks.append((s["start"], end))
        covered_to = max(covered_to, end)
    for w in range(covered_to + 1, len(lines) + 1, WINDOW):
        blocks.append((w, min(w + WINDOW - 1, len(lines))))
    return [(idx, path, a, b) for a, b in blocks]


def resolve_query(files, query, top):
    keywords = [k for k in query.lower().split() if k]
    if not keywords:
        raise XreadError("empty --query")
    word_res = [re.compile(r"\b%s\b" % re.escape(k)) for k in keywords]
    scored = []
    for idx, (path, lines, symbols) in enumerate(files):
        for bidx, bpath, a, b in _query_blocks(idx, path, lines, symbols):
            text = "\n".join(lines[a - 1:b]).lower()
            hits = sum(text.count(k) for k in keywords)
            if hits:
                # Weight by whole-word keyword coverage so a block
                # containing every query word outranks one where a single
                # common word repeats, or only appears inside longer words
                # ("building" is not a hit for "build"). Substring hits
                # still count toward volume, and max(matched, 1) keeps
                # partial-word queries ("instal") working when no block
                # has a whole-word match.
                matched = sum(1 for rx in word_res if rx.search(text))
                score = (hits * max(matched, 1) / len(keywords)
                         / max(1, b - a + 1) ** 0.5)
                scored.append(_region(bidx, bpath, a, b, score))
    scored.sort(key=lambda r: (-r["score"], r["file_index"], r["start"]))
    return _pull_in_preceding_sibling(files, scored[:top])


def _pull_in_preceding_sibling(files, regions):
    """A markdown section's payload often sits in a short sibling directly
    above the section the keywords land in (e.g. a fenced error-envelope
    under "### Error" scoring below its neighbour "### Error Codes").
    Fenced code is nearly opaque to keyword scoring, so when a returned
    region starts at a heading, extend it back over the immediately
    preceding same-level sibling if that sibling is short and carries a
    fenced block (known-issue xread-query-misses-adjacent-code-block).
    Siblings without fences stay out — prose scores on its own merits, and
    pulling it in unconditionally would pad every markdown match."""
    for r in regions:
        _, lines, symbols = files[r["file_index"]]
        heads = [s for s in symbols or () if "level" in s]
        match = next((h for h in heads if h["start"] == r["start"]), None)
        if match is None:
            continue
        prev = None  # nearest earlier heading at the same or higher level
        for h in heads:
            if h["start"] >= match["start"]:
                break
            if h["level"] <= match["level"]:
                prev = h
        if (prev is not None and prev["level"] == match["level"]
                and prev["end"] == match["start"] - 1
                and prev["end"] - prev["start"] + 1 <= ADJACENT_MAX
                and any(_MD_FENCE.match(l)
                        for l in lines[prev["start"] - 1:prev["end"]])):
            r["start"] = prev["start"]
    return regions


# -------------------------------------------------------- merge and render

def _merge(regions):
    """Per file: sort by start, merge overlapping/adjacent regions."""
    groups = {}
    for r in regions:
        groups.setdefault((r["file_index"], r["path"]), []).append(r)
    merged = []
    for (idx, path), regs in sorted(groups.items()):
        regs.sort(key=lambda r: r["start"])
        out = [dict(regs[0])]
        for r in regs[1:]:
            if r["start"] <= out[-1]["end"] + 1:
                out[-1]["end"] = max(out[-1]["end"], r["end"])
                out[-1]["score"] = max(out[-1]["score"], r["score"])
            else:
                out.append(dict(r))
        merged.append((path, out))
    return merged


def render(regions, sources):
    out = []
    for path, regs in _merge(regions):
        if out:
            out.append("")
        prev_end = None
        for r in regs:
            if prev_end is not None:
                gap = r["start"] - prev_end - 1
                out.append("… %d line%s elided …" % (gap, "s"[: gap != 1]))
            out.append("== %s:%d-%d ==" % (path, r["start"], r["end"]))
            out.extend(sources[path][r["start"] - 1:r["end"]])
            if r.get("trimmed_from"):
                gap = r["trimmed_from"] - r["end"]
                out.append("… %d more line%s elided (--max-tokens) …"
                           % (gap, "s"[: gap != 1]))
            prev_end = r["end"]
    return out


def apply_budget(regions, sources, max_tokens):
    """Drop lowest-score regions, then trim the survivor at blank lines."""
    dropped = []
    while regions:
        lines = render(regions, sources)
        if not max_tokens or _tokens_of(lines) <= max_tokens:
            break
        if len(regions) > 1:
            victim = min(regions, key=lambda r: (r["score"],
                                                 -r["file_index"],
                                                 -r["start"]))
            regions.remove(victim)
            dropped.append(victim)
            continue
        r = regions[0]
        body = sources[r["path"]][r["start"] - 1:r["end"]]
        blank = None
        for j in range(len(body) - 1, 0, -1):  # last blank line in the body
            if not body[j].strip():
                blank = j
                break
        if blank is None or r["start"] + blank - 1 <= r["start"]:
            # No blank line to cut at. Trimming at a plain line boundary is
            # worse than a paragraph boundary but far better than the
            # alternative: dropping the sole region returns nothing but a
            # note, which is the one degradation that answers no part of
            # the question. Halve toward the head until it fits.
            span = r["end"] - r["start"]
            if span > 1:
                r.setdefault("trimmed_from", r["end"])
                r["end"] = r["start"] + span // 2
                continue
            dropped.append(regions.pop())
            break
        r.setdefault("trimmed_from", r["end"])
        r["end"] = r["start"] + blank - 1
        while (r["end"] > r["start"]
               and not sources[r["path"]][r["end"] - 1].strip()):
            r["end"] -= 1
    lines = render(regions, sources)
    if dropped:
        dropped.sort(key=lambda r: (r["file_index"], r["start"]))
        if lines:
            lines.append("")
        lines.append("(dropped for --max-tokens: %s)" % ", ".join(
            "%s:%d-%d" % (r["path"], r["start"], r["end"]) for r in dropped))
    return lines


# --------------------------------------------------------------------- CLI

def _code_outline(path, symbols):
    """One (depth, line) per symbol: `path:start  kind name [start-end]`.

    Nesting is carried by indentation rather than by repeating the qualified
    name, so a method costs its own name once. The span is what makes the
    listing actionable — it tells you what a follow-up `--symbol` will cost
    before you spend it.
    """
    out = []
    for s in symbols:
        depth = s["qual"].count(".") if s.get("qual") else 0
        out.append((depth, "%s:%d  %s%s %s [%d-%d]"
                    % (path, s["start"], "  " * depth, s["kind"], s["name"],
                       s["start"], s["end"])))
    return out


def cmd_headings(files, max_tokens, problems=None):
    entries = []  # (depth, line); depth 0 is top level
    for path, lines, symbols in files:
        parse = parser_for(path)
        if parse is None:
            raise XreadError(
                "%s: --headings needs a file xread can parse "
                "(python, js/ts, rust, markdown, prisma)" % path)
        if problems and path in problems:
            # Inline, in this file's place: the other outlines still print.
            entries.append((0, "%s: %s" % (path, problems[path])))
            continue
        if not symbols:
            # Empty stdout and exit 0 read as "the tool broke" as easily
            # as "the file has no outline".
            entries.append((0, "%s: no %s (try --lines or --query)"
                            % (path, "headings" if parse is parse_markdown
                               else "symbols")))
            continue
        if parse is parse_markdown:
            top = min((h["level"] for h in symbols), default=1)
            for h in symbols:
                entries.append((h["level"] - top, "%s:%d  %s %s"
                                % (path, h["start"], "#" * h["level"],
                                   h["name"])))
        else:
            # "What's in this file?" is the precondition for --symbol: you
            # cannot ask for a symbol whose name you don't know yet. xread
            # already builds this map to serve --symbol, and repomap only
            # takes directories, so this used to be a gap between the two
            # tools that each deflected to the other.
            entries.extend(_code_outline(path, symbols))
    out = [line for _, line in entries]
    if not max_tokens or _tokens_of(out) <= max_tokens:
        return out
    # Summarize harder before truncating: hide the deepest entries first, so
    # the outline still spans the whole file. Cutting the list at the budget
    # dropped everything past the midpoint of a large file — the one part a
    # caller could not know to ask for.
    for keep in range(max(d for d, _ in entries) - 1, -1, -1):
        kept = [line for d, line in entries if d <= keep]
        hidden = len(entries) - len(kept)
        cand = kept + ["(… %d nested entr%s hidden for --max-tokens %d; "
                       "--symbol NAME shows one in full)"
                       % (hidden, "y" if hidden == 1 else "ies", max_tokens)]
        if _tokens_of(cand) <= max_tokens:
            return cand
    # Top level alone is still over: keep its head, and say how much went.
    def elided(n):
        return ("(… %d more outline entries elided for --max-tokens %d)"
                % (n, max_tokens))

    top = [line for d, line in entries if d == 0]
    used, k = 0, 0
    for line in top:
        cost = len(line) + 1 + len(elided(len(entries) - k - 1)) + 1
        if k and (used + cost) // 4 > max_tokens:
            break
        used += len(line) + 1
        k += 1
    if k == len(entries):
        # Nothing left to drop: the outline is already the floor, and a
        # "0 more entries elided" note claims a loss that did not happen.
        return top[:k]
    return top[:k] + [elided(len(entries) - k)]


def main(argv=None):
    try:  # error text carries the same non-ASCII punctuation as output;
        # a cp1252 console default turns it into invalid UTF-8 bytes
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    parser = argparse.ArgumentParser(
        prog="xread",
        description="print targeted excerpts of files instead of whole files")
    parser.add_argument("paths", nargs="+", metavar="FILE")
    parser.add_argument("--symbol", action="append", metavar="NAME",
                        help="print the named function/class/method "
                             "(or markdown section); repeatable")
    parser.add_argument("--lines", metavar="A-B",
                        help="print a line range")
    parser.add_argument("--scope", action="store_true",
                        help="expand --lines to the enclosing function/class")
    parser.add_argument("--query", metavar="TEXT",
                        help="print the top keyword-scoring blocks")
    parser.add_argument("--top", type=int, metavar="N", default=None,
                        help="query mode: blocks to return (default %d)"
                             % DEFAULT_TOP)
    parser.add_argument("--headings", action="store_true",
                        help="outline the file: markdown headings, or code "
                             "symbols with their spans")
    parser.add_argument("--max-tokens", type=int, metavar="N",
                        default=DEFAULT_MAX_TOKENS,
                        help="cap output at roughly N tokens "
                             "(default: %d, 0 = unbounded)"
                             % DEFAULT_MAX_TOKENS)
    parser.add_argument("--version", action="version",
                        version="xread %s" % __version__)
    args = parser.parse_args(argv)
    if args.top is not None and args.top < 1:
        # scored[:-1] silently dropped the last block, scored[:0] all.
        parser.error("--top must be at least 1")
    # Usage errors, not silent fallbacks (the same messages as structo): a
    # negative budget ran the ladder, an empty --query fell back to
    # --headings, and a modifier without its mode was ignored.
    if args.max_tokens < 0:
        parser.error("--max-tokens must be 0 (unbounded) or more")
    if args.query is not None and not args.query.strip():
        parser.error("empty --query")
    if args.scope and not args.lines:
        parser.error("--scope only applies to --lines")
    if args.top is not None and args.query is None:
        parser.error("--top only applies to --query")
    if args.top is None:
        args.top = DEFAULT_TOP
    # Two spellings of one file (a.py ./a.py) are read once.
    seen, paths = set(), []
    for path in args.paths:
        key = os.path.normcase(os.path.realpath(path))
        if key not in seen:
            seen.add(key)
            paths.append(path)
    args.paths = paths

    modes = [bool(args.symbol), bool(args.lines), args.query is not None,
             args.headings]
    if sum(modes) > 1:
        parser.error("at most one of --symbol, --lines, --query, "
                     "--headings may be given")
    if sum(modes) == 0:
        # Naming a file and asking to see it is the most natural first call,
        # and it is the one a reader makes before they have a symbol name to
        # ask for. Erroring there spends a round-trip to teach what the
        # outline would have shown; --headings is the bounded answer to that
        # request, so make it the default and say so rather than refusing.
        # See docs/known-issues/xread-bare-file-call-errors-instead-of-
        # defaulting.md.
        args.headings = True
        sys.stderr.write("xread: no mode given, showing --headings\n")

    code = 0
    # Partial failures — a file that does not parse, a --symbol that is not
    # found — no longer discard what did resolve. Like sgrep: the results
    # print, the failures follow on stderr (inline for --headings), exit 2.
    problems = {}  # path -> parse error
    notes = []     # stderr lines
    try:
        files = load(args.paths, problems)
        if args.headings:
            lines = cmd_headings(files, args.max_tokens, problems)
            if problems:
                code = 2
        else:
            # A parse error matters where symbols are the answer; --lines
            # and --query still serve the file's text, so only say so.
            needs_symbols = bool(args.symbol) or bool(args.lines and args.scope)
            notes += ["%s: %s" % kv for kv in problems.items()]
            if problems and needs_symbols:
                code = 2
            if args.symbol:
                unsupported = [p for p, _, s in files if s is None]
                if unsupported:
                    raise XreadError(
                        "unsupported file type for --symbol: %s"
                        % ", ".join(unsupported))
                misses = []
                regions = resolve_symbols(files, args.symbol, misses)
                if misses:
                    if not regions:  # nothing to show: a plain error
                        raise XreadError("\nxread: ".join(notes + misses))
                    notes += misses
                    code = 2
            elif args.lines:
                regions = resolve_lines(files, args.lines, args.scope)
            else:
                regions = resolve_query(files, args.query, args.top)
            sources = {path: lines for path, lines, _ in files}
            lines = apply_budget(regions, sources, args.max_tokens)
            if args.query and not regions:
                # Exit 1, like sgrep: a miss is an answer, not an error.
                lines = ['no blocks match "%s" in %s' % (
                    args.query, ", ".join(p for p, _, _ in files))]
                code = 1
    except XreadError as exc:
        print("xread: %s" % exc, file=sys.stderr)
        return 2

    try:  # echo file content byte-faithfully, not via a cp1252 console default
        # \n on every platform: Windows' \r\n costs tokens on each line
        sys.stdout.reconfigure(encoding="utf-8", errors="replace",
                               newline="\n")
    except (AttributeError, ValueError):
        pass
    if lines:
        print("\n".join(lines))
    sys.stdout.flush()  # results first, then what is missing from them
    for note in notes:
        print("xread: %s" % note, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
