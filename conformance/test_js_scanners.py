"""The four JS/TS scanner copies must read the same source the same way.

xread, repomap, repoindex and codediff each carry their own copy of the
JS/TS noise scanner (strings, comments, template and regex literals), because
every tool is a standalone CLI. The copies drifted before: each got its own
fix for the regex-literal brace bug. This suite feeds one corpus to all four
and fails when any two disagree.

Two views are compared per fixture:
  code  -- the source with comments and literals removed and all whitespace
           dropped: what each scanner thinks is code.
  end   -- the line of the `}` closing the block the first line opens: what
           the scanners are for (spans, top-level depth).
"""

import importlib.util
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TOOLS = os.path.join(ROOT, "tools")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


xread = _load("conf_xread", os.path.join(TOOLS, "xread", "xread.py"))
repomap = _load("conf_repomap", os.path.join(TOOLS, "repomap", "repomap.py"))
codediff = _load("conf_codediff",
                 os.path.join(TOOLS, "codediff", "codediff.py"))
sys.path.insert(0, os.path.join(TOOLS, "repoindex"))
from repoindex import extract as repoindex  # noqa: E402


def _line_scanner(strip, template_close, state):
    """The per-line loop xread, repomap and repoindex share: skip lines
    inside a multi-line template literal, keep code after its backtick."""
    def scan(text):
        st = dict(state)
        out = []
        for raw in text.split("\n"):
            if st["template"]:
                close = template_close(raw)
                if close == -1:
                    out.append("")
                    continue
                st["template"] = False
                raw = raw[close + 1:]
            out.append(strip(raw, st))
        return out
    return scan


_BASE = {"comment": False, "template": False}
_LINE_TOOLS = {
    "xread": _line_scanner(xread._strip_ts_noise, xread._template_close,
                           _BASE),
    "repomap": _line_scanner(repomap._strip_c_noise, repomap._template_close,
                             dict(_BASE, regex=True)),
    "repoindex": _line_scanner(repoindex._strip_js_noise,
                               repoindex._template_close, _BASE),
}


def _squash(text):
    return "".join(text.split())


def _block_end(code_lines):
    depth, opened = 0, False
    for n, code in enumerate(code_lines, 1):
        for ch in code:
            if ch == "{":
                depth, opened = depth + 1, True
            elif ch == "}":
                depth -= 1
                if opened and depth == 0:
                    return n
    return 1


def views(text):
    """{tool: (code, end)} for one source text."""
    got = {}
    for name, scan in _LINE_TOOLS.items():
        lines = scan(text)
        got[name] = (_squash("".join(lines)), _block_end(lines))
    got["codediff"] = (
        codediff._code_skeleton(text, "typescript", literals=False),
        codediff._brace_end(text, 0, 1, "typescript"))
    return got


# Each fixture opens a block on its first line, so `end` is meaningful.
CORPUS = {
    "plain": "function f() {\n  return 1;\n}\nconst g = 2;",
    "string_brace": 'function f() {\n  const s = "}";\n}\nx();',
    "single_quote_escape": "function f() {\n  const s = '\\'}';\n}\nx();",
    "line_comment_brace": "function f() {\n  // }\n}\nx();",
    "block_comment_multiline": "function f() {\n  /* }\n  } */\n}\nx();",
    "url_in_string": 'function f() {\n  u = "http://a/}";\n}\nx();',
    "template_one_line": "function f() {\n  s = `}${a}`;\n}\nx();",
    "template_multiline": "function f() {\n  s = `a\n  }\n  b`;\n}\nx();",
    "template_close_then_code": "function f() {\n  s = `a\n  `.then(() => {\n  });\n}\nx();",
    "regex_brace": "function f() {\n  const re = /\\}/g;\n}\nx();",
    "regex_class_slash": "function f() {\n  const re = /[/}]/;\n}\nx();",
    "regex_after_paren": "function f() {\n  if (/}/.test(s)) {}\n}\nx();",
    "regex_after_return": "function f() {\n  return /}/;\n}\nx();",
    "regex_after_typeof": "function f() {\n  t = typeof /}/;\n}\nx();",
    "regex_after_instanceof": "function f() {\n  a = b instanceof /}/;\n}\nx();",
    "regex_flags_dollar": "function f() {\n  r = /}/g$;\n}\nx();",
    "division": "function f() {\n  y = x / 2 / 3;\n}\nx();",
    "division_after_paren": "function f() {\n  y = (a) / 2 + b / {}.c;\n}\nx();",
    "division_after_string": 'function f() {\n  y = "8" / 2; z = {a: 1 / 3};\n}\nx();',
    "division_after_regex": "function f() {\n  y = /a/ / 2; z = {a: 1 / 3};\n}\nx();",
    "unterminated_slash": "function f() {\n  y = a\n    / b;\n}\nx();",
    "jsx_closing_tag": "function f() {\n  return <p>a</p>{b && <i/>};\n}\nx();",
    "jsx_self_closing": "function f() {\n  return <A x={1} />;\n}\nx();",
    "nested_braces": "function f() {\n  if (a) { b(); }\n  { c(); }\n}\nx();",
}

# Known, accepted differences: pinned strict so a fix that removes one shows
# up as an XPASS to delete from here.
KNOWN_DIVERGENT = {
    # The line scanners cannot see a backslash-newline continuation inside a
    # string; codediff, scanning the whole text, can.
    "string_line_continuation": 'function f() {\n  s = "a\\\n}";\n}\nx();',
}


def _agree(text):
    got = views(text)
    ref = got["xread"]
    return all(v == ref for v in got.values()), got


@pytest.mark.parametrize("name", sorted(CORPUS))
def test_scanners_agree(name):
    ok, got = _agree(CORPUS[name])
    assert ok, "\n".join("%-9s end=%s code=%r" % (t, e, c)
                         for t, (c, e) in got.items())


@pytest.mark.parametrize("name", sorted(KNOWN_DIVERGENT))
@pytest.mark.xfail(strict=True, reason="known scanner difference")
def test_known_divergence(name):
    ok, _ = _agree(KNOWN_DIVERGENT[name])
    assert ok


def test_corpus_blocks_close_where_expected():
    # Agreement alone would pass if all four were wrong the same way.
    for name, text in CORPUS.items():
        want = text.split("\n").index("}") + 1
        assert views(text)["xread"][1] == want, name
