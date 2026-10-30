import contextlib
import io
import json
import os
import re
import socket
import subprocess
import sys

import pytest

from conftest import g, write

import codediff

CODEDIFF = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "codediff.py")

HAS_TOMLLIB = codediff.tomllib is not None


def run(repo, *args, cwd=None):
    """codediff.main in-process, returned like a finished subprocess.

    A fresh interpreter per call cost ~0.25 s (startup plus the repoindex
    import) on each of ~150 calls; the git spawns inside codediff, which
    are the product's own cost, are unchanged. `run_cli` keeps the real
    entry point covered."""
    out, err = io.StringIO(), io.StringIO()
    old = os.getcwd()
    os.chdir(str(cwd or repo))
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = codediff.main(list(args))
    finally:
        os.chdir(old)
    return subprocess.CompletedProcess(args, code, out.getvalue(),
                                       err.getvalue())


def run_cli(repo, *args, cwd=None):
    env = dict(os.environ, PYTHONIOENCODING="utf-8",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull,
               GIT_CONFIG_NOSYSTEM="1")
    return subprocess.run([sys.executable, CODEDIFF, *args],
                          cwd=str(cwd or repo), capture_output=True,
                          text=True, encoding="utf-8", env=env)


def run_json(repo, *args, cwd=None):
    proc = run(repo, "--json", *args, cwd=cwd)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def est_tokens(text):
    return sum(len(l.encode("utf-8")) + 1 for l in text.splitlines()) // 4


# ------------------------------------------------------------- inputs ---

def test_worktree_default(repo):
    proc = run_cli(repo)      # the real entry point, in a fresh interpreter
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("codediff: working tree vs HEAD")


def test_no_changes(tmp_path):
    from conftest import base_repo
    work = base_repo(tmp_path)
    proc = run(work)
    assert proc.returncode == 0
    assert "no changes" in proc.stdout


def test_unknown_revision_exit_2(repo):
    proc = run(repo, "no-such-ref")
    assert proc.returncode == 2
    assert "unknown revision" in proc.stderr


def test_ref_range_staged_same_model(repo):
    """Working tree vs REF, A..B, and --staged agree for equal content."""
    g(repo, "add", "-A")
    g(repo, "commit", "-m", "change")
    docs = [run_json(repo, "HEAD~1"),          # worktree vs ref
            run_json(repo, "HEAD~1..HEAD")]    # range
    g(repo, "reset", "--soft", "HEAD~1")
    docs.append(run_json(repo, "--staged"))    # index vs HEAD
    for doc in docs:
        doc.pop("target")
    assert docs[0] == docs[1] == docs[2]


def test_subdir_invocation_matches_root(repo):
    at_root = run(repo)
    in_subdir = run(repo, cwd=os.path.join(str(repo), "src"))
    assert at_root.stdout == in_subdir.stdout


# ----------------------------------------------------- classification ---

def test_signature_change_in_api(repo):
    out = run(repo).stdout
    assert "~ def login(user): → def login(user, mfa=None):" in out
    line = next(l for l in out.splitlines() if "def login" in l)
    assert line.rstrip().endswith("src/auth/core.py:4")


def test_rename_not_remove_plus_add(repo):
    out = run(repo).stdout
    assert "~ area → compute_area (renamed)" in out
    assert "- area()" not in out
    assert "+ compute_area()" not in out


def test_const_value_change(repo):
    out = run(repo).stdout
    line = next(l for l in out.splitlines() if "RETRY_COUNT" in l)
    assert "3 → 5" in line


def test_body_details_conditional_and_call(repo):
    out = run(repo).stdout
    line = next(l for l in out.splitlines()
                if l.lstrip().startswith("~ login()"))
    assert "+1 conditional" in line
    assert "+call: verify_mfa" in line


def test_default_value_change(repo):
    out = run(repo).stdout
    line = next(l for l in out.splitlines() if "fetch()" in l)
    assert "default 30 → 60" in line


def test_removed_deprecated(repo):
    out = run(repo).stdout
    assert "- validate_token() (func, public, was deprecated)" in out


# -------------------------------------------------------------- tests ---

def _add_suite(repo, n=29):
    body = "".join("def test_case_%d():\n    assert %d\n\n\n" % (i, i)
                   for i in range(n))
    write(repo, "tests/test_graph.py",
          "def _manifest():\n    return {}\n\n\n" + body)


def test_new_tests_collapse_to_counts_not_api(repo):
    """The whole point of the summary is signal ordering: 29 test names must
    not bury the one genuinely new piece of public surface."""
    _add_suite(repo)
    doc = run_json(repo)
    assert not [e for e in doc["api"] if "test_case" in e["text"]]
    assert not [e for e in doc["behavior"] if "test_case" in e["text"]]
    entry = next(e for e in doc["tests"] if e["path"] == "tests/test_graph.py")
    assert entry["text"] == "+29 tests, +1 helper"


def test_tests_section_rendered_with_its_own_heading(repo):
    _add_suite(repo)
    out = run(repo).stdout
    assert "Tests" in out
    assert "+29 tests, +1 helper" in out
    assert "test_case_0" not in out


def test_test_symbols_do_not_drive_the_behavior_delta_flag(repo):
    """A better-tested change must not read as a riskier one."""
    before = [f for f in run_json(repo)["risk_flags"]
              if "large behavior delta" in f["text"]]
    _add_suite(repo)
    after = [f for f in run_json(repo)["risk_flags"]
             if "large behavior delta" in f["text"]]
    assert before == after


def test_changed_test_body_reported_as_a_count(repo):
    write(repo, "tests/test_core.py",
          "from src.auth.core import login\n\n\n"
          "def test_login():\n    assert login('u', mfa='x')\n")
    doc = run_json(repo)
    entry = next(e for e in doc["tests"] if e["path"] == "tests/test_core.py")
    assert entry["text"] == "~1 test"


def test_mechanical_formatting_one_line(repo):
    out = run(repo).stdout
    fmt_lines = [l for l in out.splitlines() if "src/fmt.py" in l]
    assert len(fmt_lines) == 1
    assert "formatting/comment-only" in fmt_lines[0]


def test_js_url_change_is_not_comment_only(tmp_path):
    """A `//` inside a string is text: an endpoint swap is not mechanical."""
    from conftest import base_repo
    work = base_repo(tmp_path)
    write(work, "src/api.js",
          'export const API = "https://api.prod.example.com/v1";\n')
    g(work, "add", "-A")
    g(work, "commit", "-m", "api")
    write(work, "src/api.js",
          'export const API = "https://evil.example.net/v1";\n')
    out = run(work).stdout
    assert "formatting/comment-only" not in out, out
    assert "src/api.js" in out


@pytest.mark.parametrize("lang,before,after,mechanical", [
    ("javascript", 'const u = "https://a/x";\n', 'const u = "https://b/x";\n',
     False),
    ("javascript", "const u = 'a /* b';\n", "const u = 'a /* c';\n", False),
    ("javascript", "const t = `x\n// y`;\n", "const t = `x\n// z`;\n", False),
    ("javascript", "const r = /\\/*x/;\n", "const r = /\\/*y/;\n", False),
    ("javascript", "const r = /[/]a/;\n", "const r = /[/]b/;\n", False),
    ("javascript", "const s = 'a b';\n", "const s = 'a  b';\n", False),
    ("go", "var p = `C:\\`\n// old\n", "var p = `C:\\`\n// new\n", True),
    ("javascript", "f(1); // old\n/* a */\n", "f( 1 );  // new\n/* b */\n",
     True),
    ("javascript", "const half = a / 2; // x\n",
     "const half = a / 2; // y\n", True),
])
def test_code_skeleton_keeps_literals(lang, before, after, mechanical):
    same = (codediff._code_skeleton(before, lang)
            == codediff._code_skeleton(after, lang))
    assert same is mechanical


@pytest.mark.parametrize("src,end", [
    # The `}` of a regex literal closed the body: a span ended at line 2.
    ("function f() {\n  const re = /\\}/g;\n  return re;\n}\n", 4),
    ("function f() {\n  if (/[/}]/.test(s)) {}\n  return 1;\n}\n", 4),
    ("function f() {\n  return /}/;\n}\n", 3),
    # Division stays division, also after a string or a regex.
    ('function f() {\n  y = "8" / 2; z = {a: 1 / 3};\n}\n', 3),
    ("function f() {\n  y = /a/ / 2; z = {a: 1 / 3};\n}\n", 3),
    # A JSX closing tag is not a regex (`<` no longer permits one).
    ("function f() {\n  return <p>a</p>{b && <i/>};\n}\n", 3),
])
def test_brace_end_reads_js_regex_literals(src, end):
    assert codediff._brace_end(src, 0, 1, "javascript") == end


def test_mechanical_imports_reshuffled(repo):
    out = run(repo).stdout
    app_lines = [l for l in out.splitlines() if "src/app.py" in l]
    assert len(app_lines) == 1
    assert "imports reshuffled" in app_lines[0]


def test_js_signature_change(repo):
    doc = run_json(repo)
    js = [e for e in doc["api"] if e["path"] == "src/widget.js"]
    assert len(js) == 1
    assert "render(el) → " in js[0]["text"]
    assert "render(el, opts)" in js[0]["text"]


# --------------------------------------------------------------- risk ---

def test_sensitive_path_flag_with_reason(repo):
    out = run(repo).stdout
    line = next(l for l in out.splitlines()
                if "sensitive path: 'auth'" in l)
    assert re.search(r"src/auth/core\.py:\d+", line)


def test_public_api_flag(repo):
    out = run(repo).stdout
    assert "public API surface touched" in out


def test_no_ordinal_grade(repo):
    out = run(repo).stdout
    for grade in ("HIGH", "MEDIUM", "LOW"):
        assert grade not in out


@pytest.mark.skipif(not HAS_TOMLLIB, reason="tomllib requires Python 3.11+")
def test_keywords_configurable(repo):
    write(repo, ".codediff.toml",
          '[risk]\nkeywords = ["shapes"]\n')
    out = run(repo).stdout
    assert "sensitive path: 'shapes'" in out
    assert "sensitive path: 'auth'" not in out


def test_note_without_index(repo):
    out = run(repo).stdout
    assert "no .repoindex index" in out


def test_tests_table_stale_flag(indexed_repo):
    """auth/core.py has a covering test that did not change."""
    out = run(indexed_repo).stdout
    line = next(l for l in out.splitlines()
                if "matching tests not changed" in l)
    assert "src/auth/core.py:" in line
    assert "no known tests cover" in out  # fmt/shapes/client have none


def test_tests_changed_clears_stale_flag(indexed_repo):
    write(indexed_repo, "tests/test_core.py",
          "from src.auth.core import login\n\n\n"
          "def test_login():\n    assert login('u', mfa='x')\n")
    out = run(indexed_repo).stdout
    assert "matching tests not changed" not in out


# ------------------------------------------------------------ outputs ---

def test_every_finding_has_path_line(repo):
    out = run(repo).stdout
    findings = [l for l in out.splitlines()
                if l.startswith("  ") and "collapsed" not in l]
    assert findings
    for line in findings:
        assert re.search(r"\S+:\d+$", line.rstrip()), line


def test_json_roundtrip_mirrors_text(repo):
    doc = run_json(repo)
    text = run(repo).stdout
    for sec, title in (("api", "API changes"),
                       ("behavior", "Behavior changes"),
                       ("removed", "Removed"), ("mechanical", "Mechanical")):
        assert isinstance(doc[sec], list)
        for e in doc[sec]:
            assert set(e) == {"text", "path", "line"}
        block = text.split(title, 1)[1].split("\n\n", 1)[0]
        assert len([l for l in block.splitlines() if l.startswith("  ")]) \
            == len(doc[sec])
    assert doc["risk_flags"]


def test_max_tokens_collapses_mechanical_first(repo):
    full = run(repo).stdout
    budget = est_tokens(full) - 1
    capped = run(repo, "--max-tokens", str(budget)).stdout
    assert "(reduced for --max-tokens: mechanical collapsed to a count)" \
        in capped
    assert "Mechanical: 2 (collapsed for --max-tokens)" in capped
    assert est_tokens(capped) <= budget


def test_max_tokens_never_drops_risk(repo):
    capped = run(repo, "--max-tokens", "30").stdout
    assert "Risk flags" in capped
    assert "sensitive path: 'auth'" in capped


def test_determinism(repo):
    assert run_cli(repo).stdout == run_cli(repo).stdout == run(repo).stdout


def test_version():
    proc = subprocess.run([sys.executable, CODEDIFF, "--version"],
                          capture_output=True, text=True)
    assert proc.returncode == 0
    assert proc.stdout.strip() == "codediff %s" % codediff.__version__


# ------------------------------------------------------------ offline ---

def test_offline_no_network(repo, monkeypatch, capsys):
    """Default path opens no sockets (in-process, socket doubles trap)."""
    def _boom(*a, **k):
        raise AssertionError("network access attempted")
    monkeypatch.setattr(socket, "socket", _boom)
    monkeypatch.setattr(socket, "create_connection", _boom)
    monkeypatch.chdir(str(repo))
    assert codediff.main([]) == 0
    out = capsys.readouterr().out
    assert "Risk flags" in out


# ------------------------------------------- default token cap (ADR-007)

def test_default_max_tokens_is_on():
    assert codediff.DEFAULT_MAX_TOKENS > 0


def test_json_is_not_capped_by_the_default(repo):
    """A truncated payload is not parseable, so --json stays full."""
    data = run_json(repo)
    assert isinstance(data, dict)


# ------------------------------------------------- git discovery ceiling

def test_git_env_sets_a_ceiling_at_home(monkeypatch):
    """Without a ceiling, a run outside any project climbs to $HOME; on a
    machine whose home is itself a repo, that silently adopts it and scans
    the whole home tree -- a multi-minute hang that looks like work."""
    monkeypatch.delenv("GIT_CEILING_DIRECTORIES", raising=False)
    monkeypatch.delenv("CODEDIFF_NO_CEILING", raising=False)
    env = codediff._git_env()
    assert env["GIT_CEILING_DIRECTORIES"] == os.path.expanduser("~")


def test_git_env_respects_a_user_set_ceiling(monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", "/somewhere/else")
    monkeypatch.delenv("CODEDIFF_NO_CEILING", raising=False)
    assert codediff._git_env()["GIT_CEILING_DIRECTORIES"] == "/somewhere/else"


def test_git_env_escape_hatch_disables_the_ceiling(monkeypatch):
    """The one repo the ceiling excludes is a repo located exactly at
    $HOME (a dotfiles checkout); this is how you point the tool at it."""
    monkeypatch.delenv("GIT_CEILING_DIRECTORIES", raising=False)
    monkeypatch.setenv("CODEDIFF_NO_CEILING", "1")
    assert "GIT_CEILING_DIRECTORIES" not in codediff._git_env()


def test_repo_below_the_ceiling_is_still_found(repo, monkeypatch):
    """The ceiling stops the walk at $HOME; everything under it must still
    resolve normally from a subdirectory."""
    sub = repo / "nested" / "deeper"
    sub.mkdir(parents=True)
    monkeypatch.chdir(sub)
    root = codediff._git("rev-parse", "--show-toplevel").strip()
    assert os.path.realpath(root) == os.path.realpath(str(repo))


# --------------------------------------------------- markdown structure ---
# docs/known-issues/codediff-skips-markdown-so-doc-heavy-diffs-read-as-trivial

DOC_V1 = """\
# Spec

Intro line.

## Layout

Nine top-level entries.

## Commands

```bash
make build
```
"""


def _doc_repo(tmp_path, after, before=DOC_V1):
    from conftest import base_repo
    work = base_repo(tmp_path)
    write(work, "SPEC.md", before)
    g(work, "add", "-A")
    g(work, "commit", "-m", "add spec")
    write(work, "SPEC.md", after)
    return work


def test_markdown_body_change_lands_in_docs_not_unanalyzed(tmp_path):
    repo = _doc_repo(tmp_path, DOC_V1.replace("Nine top-level",
                                              "Thirteen top-level"))
    doc = run_json(repo)
    assert "SPEC.md" not in doc["unanalyzed"]
    texts = [e["text"] for e in doc["docs"]]
    assert any(t.startswith("~ Layout") and "body" in t for t in texts), texts


def test_markdown_fenced_code_change_is_named(tmp_path):
    repo = _doc_repo(tmp_path, DOC_V1.replace("make build", "make release"))
    texts = [e["text"] for e in run_json(repo)["docs"]]
    assert any("Commands" in t and "fenced code changed" in t
               for t in texts), texts


def test_markdown_added_and_removed_sections(tmp_path):
    after = DOC_V1.replace("## Layout\n\nNine top-level entries.\n\n",
                           "## Gotchas\n\nOne bullet.\n\n")
    texts = [e["text"] for e in run_json(_doc_repo(tmp_path, after))["docs"]]
    assert any(t.startswith("+ Gotchas") for t in texts), texts
    assert any(t.startswith("- Layout") for t in texts), texts


def test_markdown_new_document_collapses_to_one_line(tmp_path):
    """A wholly new doc is one fact, like a new test file's count."""
    from conftest import base_repo
    work = base_repo(tmp_path)
    write(work, "NEW.md", DOC_V1)
    entries = [e for e in run_json(work)["docs"] if e["path"] == "NEW.md"]
    assert len(entries) == 1, entries
    assert entries[0]["text"] == "+ new document, 3 sections"


def test_markdown_untouched_sections_are_silent(tmp_path):
    repo = _doc_repo(tmp_path, DOC_V1.replace("Nine top-level",
                                              "Thirteen top-level"))
    texts = [e["text"] for e in run_json(repo)["docs"]]
    assert not any("Commands" in t for t in texts), texts


def test_markdown_whitespace_only_change_is_silent(tmp_path):
    repo = _doc_repo(tmp_path, DOC_V1.replace("Intro line.",
                                              "Intro line.   "))
    assert [e["text"] for e in run_json(repo)["docs"]] == []


def test_markdown_findings_carry_path_line(tmp_path):
    repo = _doc_repo(tmp_path, DOC_V1.replace("Nine top-level",
                                              "Thirteen top-level"))
    for e in run_json(repo)["docs"]:
        assert e["path"] and e["line"] >= 1


def test_docs_section_rendered_with_its_own_heading(tmp_path):
    repo = _doc_repo(tmp_path, DOC_V1.replace("Nine top-level",
                                              "Thirteen top-level"))
    proc = run(repo, "--max-tokens", "0")
    assert proc.returncode == 0, proc.stderr
    assert "Doc changes" in proc.stdout


# ------------------------------------------- unanalyzed stated as a share ---

def test_unanalyzed_note_reports_share_of_files(repo):
    write(repo, "logo.bin", "\0\0\0binary\0\0\0")
    proc = run(repo, "--max-tokens", "0")
    assert re.search(r"\d+ of \d+ files.*not analyzed", proc.stdout), \
        proc.stdout
    assert "logo.bin" in proc.stdout


def test_unanalyzed_share_in_json(repo):
    write(repo, "logo.bin", "\0\0\0binary\0\0\0")
    share = run_json(repo)["unanalyzed_share"]
    assert share["files"] == 1
    assert share["total_files"] > 1
    assert 0 <= share["percent_of_changed_lines"] <= 100


def test_no_unanalyzed_note_when_everything_analyzed(repo):
    proc = run(repo, "--max-tokens", "0")
    assert "not analyzed" not in proc.stdout
    assert run_json(repo)["unanalyzed"] == []


# ------------------------------------------------ v0.4.1 review fixes

def _mini_repo(tmp_path, files):
    work = tmp_path / "mini"
    work.mkdir()
    g(work, "init", "-b", "main")
    for rel, content in files.items():
        write(work, rel, content)
    g(work, "add", "-A")
    g(work, "commit", "-m", "base")
    return work


PAINT_V1 = 'def paint(color="#fff"):\n    x = 1\n    return color\n'


def test_hash_in_a_string_default_is_not_a_comment(tmp_path):
    """Splitting on a bare `#` cut the signature at the quote; it then ran
    into the body, and a body edit was reported as a changed default."""
    work = _mini_repo(tmp_path, {"m.py": PAINT_V1})
    write(work, "m.py", PAINT_V1.replace("x = 1", "x = 2"))
    doc = run_json(work, "--no-update")
    texts = [e["text"] for e in doc["behavior"] + doc["api"]]
    assert texts == ["~ paint()  1 → 2"]
    write(work, "m.py", PAINT_V1.replace('"#fff"', '"#000"'))
    doc = run_json(work, "--no-update")
    texts = [e["text"] for e in doc["behavior"] + doc["api"]]
    assert texts == ['~ paint()  default "#fff" → "#000"']


def test_py_code_separates_comments_from_strings():
    assert codediff._py_code('def f(c="#a"):  # note') == (
        'def f(c="#a"):', 'def f(c=""):')
    assert codediff._py_code("def f(s='(', t=\"it's\"):")[1] == \
        "def f(s='', t=\"\"):"
    assert codediff._py_code(r'x = "a\"#b"  # c')[0] == r'x = "a\"#b"'


def test_bom_python_file_is_analyzed(tmp_path):
    """A BOM is U+FEFF to ast.parse: both sides failed, every symbol
    vanished, and the change summarized as nothing."""
    bom = "\ufeff"
    work = _mini_repo(tmp_path, {"b.py": bom + "def f():\n    return 1\n"})
    write(work, "b.py", bom + "def f():\n    return 2\n")
    doc = run_json(work, "--no-update")
    assert [e["text"] for e in doc["behavior"]] == ["~ f()  1 → 2"]


def test_unanalyzed_list_is_capped_on_reduced_rungs(tmp_path):
    """Every unanalyzed name was listed at every rung, so a diff full of
    assets kept the floor O(files) and the budget unreachable."""
    files = {"asset_%03d.bin" % i: "a\n" for i in range(300)}
    files["m.py"] = PAINT_V1
    work = _mini_repo(tmp_path, files)
    for i in range(300):
        write(work, "asset_%03d.bin" % i, "b\n")
    write(work, "m.py", PAINT_V1.replace("x = 1", "x = 2"))
    full = run(work, "--no-update", "--max-tokens", "0").stdout
    assert "asset_299.bin" in full                    # unbounded: all named
    proc = run(work, "--no-update", "--max-tokens", "300")
    assert proc.returncode == 0
    assert est_tokens(proc.stdout) <= 300
    assert "300 of 301 files" in proc.stdout
    assert "… (+295 more)" in proc.stdout


def test_jest_and_mocha_test_dirs_are_tests(tmp_path):
    """`__tests__/` and `test/` hold tests whatever their files are called;
    they used to be analyzed as source."""
    js = "export function t1() {\n  return 1;\n}\n"
    work = _mini_repo(tmp_path, {"src/__tests__/widget.js": js,
                                 "test/helpers.js": js})
    write(work, "src/__tests__/widget.js", js.replace("1", "2"))
    write(work, "test/helpers.js", js.replace("1", "3"))
    doc = run_json(work, "--no-update")
    assert doc["behavior"] == [] and doc["api"] == []
    assert sorted(e["path"] for e in doc["tests"]) == [
        "src/__tests__/widget.js", "test/helpers.js"]


def test_index_under_a_hash_path_is_read_only(tmp_path):
    """Unquoted, `#` began the sqlite URI fragment: `?mode=ro` was dropped,
    an empty db appeared beside the repo, and "no such table: tests"
    escaped as a traceback."""
    from conftest import REPOINDEX
    work = tmp_path / "C#proj"
    work.mkdir()
    g(work, "init", "-b", "main")
    write(work, "m.py", "def a():\n    return 1\n")
    g(work, "add", "-A")
    g(work, "commit", "-m", "base")
    proc = subprocess.run([sys.executable, REPOINDEX, "--root", str(work),
                           "build"], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    write(work, "m.py", "def a():\n    return 5\n")
    proc = run(work, "--no-update")
    assert proc.returncode == 0, proc.stderr
    assert "no known tests cover 1 changed file" in proc.stdout
    assert sorted(os.listdir(tmp_path)) == ["C#proj"]


# ------------------------------------------------ v0.6.0 review fixes

def _tiny_repo(tmp_path, files):
    work = tmp_path / "w"
    work.mkdir()
    g(work, "init", "-b", "main")
    for rel, text in files.items():
        write(work, rel, text)
    g(work, "add", "-A")
    g(work, "commit", "-m", "base")
    return work


def test_untracked_path_with_space_is_analyzed(tmp_path):
    work = _tiny_repo(tmp_path, {"a.py": "x = 1\n"})
    write(work, "my file.py", "def hello():\n    return 1\n")
    doc = run_json(work)
    assert doc["unanalyzed"] == []
    assert any("hello" in e["text"] and e["path"] == "my file.py"
               for sec in ("api", "behavior") for e in doc[sec]), doc


def test_rename_counts_its_own_lines_in_the_share(tmp_path):
    body = "".join("def f%d():\n    return %d\n\n\n" % (n, n)
                   for n in range(38))
    work = _tiny_repo(tmp_path, {"mod.py": body, "notes.txt": "a\n"})
    g(work, "mv", "mod.py", "mod2.py")
    write(work, "mod2.py", body + "def extra():\n    return 0\n")
    write(work, "notes.txt", "a\nb\nc\n")
    g(work, "add", "-A")
    share = run_json(work, "--staged")["unanalyzed_share"]
    assert share["percent_of_changed_lines"] == 50, share


@pytest.mark.skipif(not HAS_TOMLLIB, reason="tomllib requires Python 3.11+")
def test_risk_not_a_table_is_an_error_not_a_traceback(repo):
    write(repo, ".codediff.toml", "risk = 5\n")
    proc = run(repo)
    assert proc.returncode == 2
    assert "[risk] must be a table" in proc.stderr
    assert "Traceback" not in proc.stderr


def test_broken_index_is_a_note_not_a_traceback(repo):
    os.makedirs(os.path.join(str(repo), ".repoindex"))
    with open(os.path.join(str(repo), ".repoindex", "index.db"), "wb") as fh:
        fh.write(b"not a database at all" * 10)
    proc = run(repo, "--no-update")
    assert proc.returncode == 0, proc.stderr
    assert "test-coverage flags unavailable" in proc.stdout


def test_form_feed_does_not_misplace_a_body_change(tmp_path):
    """str.splitlines() broke on the form feed, so ast's line numbers
    indexed the wrong lines: f's edit read as module-level code at :6."""
    work = _tiny_repo(tmp_path, {
        "m.py": "import os\n\x0c\ndef f():\n    x = 1\n    return x\n"})
    write(work, "m.py", "import os\n\x0c\ndef f():\n    x = 1\n"
                        "    return x + 1\n")
    doc = run_json(work)
    assert [(e["text"], e["line"]) for e in doc["behavior"]] == [
        ("~ f()  body changed", 3)]


def test_rust_change_is_analyzed_not_skipped(tmp_path):
    """known-issue xread-symbol-and-codediff-skip-rust: a .rs change was
    listed under 'not analyzed' instead of read as API/behavior/removed."""
    base = ("pub struct Doc {\n    text: String,\n}\n\n"
            "impl Doc {\n    pub fn len(&self) -> usize {\n"
            "        self.text.len()\n    }\n}\n\n"
            "pub fn old_helper() -> u8 {\n    1\n}\n")
    work = _tiny_repo(tmp_path, {"src/lib.rs": base})
    write(work, "src/lib.rs",
          base.replace("len(&self)", "len(&self, trim: bool)")
              .replace("self.text.len()", "if trim { 0 } else { 1 }")
              .replace("old_helper", "new_helper"))
    proc = run(work)
    assert proc.returncode == 0, proc.stderr
    assert "not analyzed" not in proc.stdout
    assert "len" in proc.stdout
    # the same body under a new name reads as a rename, not add + remove
    assert "old_helper" in proc.stdout and "new_helper" in proc.stdout


def _changelog(*versions):
    out = ["# Changelog", ""]
    for ver, added, fixed in versions:
        out += ["## [%s]" % ver, "", "### Added", ""]
        out += ["- added %s %d" % (ver, k) for k in range(added)]
        out += ["", "### Fixed", ""]
        out += ["- fixed %s %d" % (ver, k) for k in range(fixed)]
        out.append("")
    return "\n".join(out)


def test_markdown_inserted_version_is_one_new_section(tmp_path):
    """known-issue codediff-repeated-markdown-headings-misreported: a new
    version entry shifted every later `### Added`/`### Fixed` pairing."""
    old = _changelog(("1.2.0", 4, 3), ("1.1.0", 5, 2), ("1.0.0", 6, 1))
    work = _tiny_repo(tmp_path, {"CHANGELOG.md": old})
    write(work, "CHANGELOG.md",
          _changelog(("1.3.0", 2, 1), ("1.2.0", 4, 3), ("1.1.0", 5, 2),
                     ("1.0.0", 6, 1)))
    doc = run_json(work)
    assert [e["text"] for e in doc["docs"]] == [
        "+ [1.3.0] (new section)",
        "+ Added (new section, 2 lines)",
        "+ Fixed (new section, 1 line)",
    ]


def test_markdown_repeated_heading_under_one_parent_pairs_by_content(
        tmp_path):
    """A second `### Added` inserted above an existing one under the same
    version is one new section, not an edit of both."""
    old = ("## [Unreleased]\n\n### Added\n\n- a\n- b\n- c\n\n"
           "### Fixed\n\n- x\n")
    new = ("## [Unreleased]\n\n### Added\n\n- brand new 1\n- brand new 2\n\n"
           "### Added\n\n- a\n- b\n- c\n\n### Fixed\n\n- x\n")
    work = _tiny_repo(tmp_path, {"CHANGELOG.md": old})
    write(work, "CHANGELOG.md", new)
    doc = run_json(work)
    assert [e["text"] for e in doc["docs"]] == [
        "+ Added (new section, 2 lines)"]


def test_markdown_edit_in_repeated_section_still_reported(tmp_path):
    old = _changelog(("1.1.0", 3, 1), ("1.0.0", 3, 1))
    work = _tiny_repo(tmp_path, {"CHANGELOG.md": old})
    write(work, "CHANGELOG.md", old.replace("- added 1.0.0 0",
                                            "- added 1.0.0 0\n- extra"))
    doc = run_json(work)
    assert [e["text"] for e in doc["docs"]] == [
        "~ Added (body +1 line)"]


# ------------------------------------------- 2026-10-29 audit wave 2 fixes

def _commit(work, files, msg="change"):
    for rel, text in files.items():
        write(work, rel, text)
    g(work, "add", "-A")
    g(work, "commit", "-m", msg)


AREA_RS = "pub fn area(w: u32, h: u32) -> u32 {\n    w * h\n}\n"


def test_type_width_change_is_a_signature_change(tmp_path):
    """`u32` → `u64` masked the digits as numeric literals, so the edit read
    as `body changed` with no API entry and no public-API flag."""
    work = _tiny_repo(tmp_path, {"lib.rs": AREA_RS})
    _commit(work, {"lib.rs": AREA_RS.replace("u32", "u64")})
    doc = run_json(work, "--no-update", "HEAD~1..HEAD")
    assert [e["text"] for e in doc["api"]] == [
        "~ pub fn area(w: u32, h: u32) -> u32 → "
        "pub fn area(w: u64, h: u64) -> u64"]
    assert doc["behavior"] == []
    assert any("public API" in str(f) for f in doc["risk_flags"]), doc["risk_flags"]


@pytest.mark.parametrize("old,new", [
    ("func F(a int32) int32", "func F(a int64) int64"),
    ("function f(b: Uint8Array)", "function f(b: Uint16Array)"),
    ("def f(v: Vec2):", "def f(v: Vec3):"),
])
def test_digits_inside_identifiers_are_not_literals(old, new):
    assert codediff._mask_literals(old) != codediff._mask_literals(new)


def test_real_numeric_defaults_still_mask():
    assert codediff._mask_literals("def f(x=1, y=2.5):") == \
        codediff._mask_literals("def f(x=3, y=4.0):")


@pytest.mark.parametrize("spec", ["HEAD^@", "HEAD^!", "HEAD^@..HEAD"])
def test_multi_revision_spec_is_rejected(tmp_path, spec):
    """`rev-parse --verify` exits 1 on `HEAD^@` but still prints every
    parent, and the non-empty stdout passed as one revision."""
    work = _tiny_repo(tmp_path, {"a.py": "x = 1\n"})
    g(work, "checkout", "-q", "-b", "side")
    _commit(work, {"b.py": "y = 1\n"})
    g(work, "checkout", "-q", "main")
    _commit(work, {"c.py": "z = 1\n"})
    g(work, "merge", "-q", "--no-ff", "-m", "merge", "side")
    proc = run(work, "--no-update", spec)
    assert proc.returncode == 2, proc.stdout
    assert "unknown revision: %s" % spec.split("..")[0] in proc.stderr
    assert proc.stdout == ""


WEB_TS = ('export function greet(name: string): string {\n'
          '  return "hi " + name;\n'
          '}\n'
          'export class Box {\n'
          '  open(): void {\n'
          '    console.log("open");\n'
          '  }\n'
          '}\n')
UTIL_GO = ("package util\n\n"
           "func Add(a int, b int) int {\n"
           "\treturn a + b\n"
           "}\n")


@pytest.mark.parametrize("rel,src,old,new,want", [
    ("web.ts", WEB_TS, '"hi "', '"hello "', ['~ greet()  "hi " → "hello "']),
    ("web.ts", WEB_TS, 'log("open")', 'log("opened")',
     ['~ Box  "open" → "opened"', '~ Box.open()  "open" → "opened"']),
    ("util.go", UTIL_GO, "a + b", "a - b", ["~ Add()  body changed"]),
])
def test_brace_language_body_edit_names_its_symbol(tmp_path, rel, src, old,
                                                   new, want):
    """repoindex gives JS/TS/Go symbols one-line spans, so a body line was
    inside no symbol and read as `module-level code changed`."""
    work = _tiny_repo(tmp_path, {rel: src})
    _commit(work, {rel: src.replace(old, new)})
    doc = run_json(work, "--no-update", "HEAD~1..HEAD")
    assert [e["text"] for e in doc["behavior"]] == want
    assert doc["api"] == []


def test_brace_end_skips_braces_in_strings_comments_and_param_types():
    src = ('function f(o: {a: number}) {\n'
           '  const s = "}"; // }\n'
           '  /* } */ return o;\n'
           '}\n'
           'export const X = 1;\n')
    assert codediff._brace_end(src, 0, 1, "typescript") == 4
    assert codediff._brace_end(src, src.index("export"), 5,
                               "typescript") == 5



MOVE_PY = ("def alpha(x):\n    return x + 1\n\n\n"
           "def beta(y):\n    return y * 2\n")
MOVE_MD = ("# Tool\n\nIntro.\n\n## Install\n\npip install tool\n\n"
           "## Usage\n\nRun it.\n")


def test_moved_function_is_reported(tmp_path):
    """Swapping two unchanged functions printed no section at all."""
    work = _tiny_repo(tmp_path, {"lib.py": MOVE_PY})
    alpha, beta = MOVE_PY.split("\n\n\n")
    _commit(work, {"lib.py": beta + "\n\n\n" + alpha + "\n"})
    doc = run_json(work, "--no-update", "HEAD~1..HEAD")
    assert [(e["text"], e["line"]) for e in doc["mechanical"]] == [
        ("beta() moved (no content change)", 1)]
    assert doc["behavior"] == doc["api"] == []


def test_moved_class_reports_the_class_not_its_methods(tmp_path):
    cls = "class Box:\n    def open(self):\n        return 1\n"
    work = _tiny_repo(tmp_path, {"lib.py": MOVE_PY + "\n\n" + cls})
    _commit(work, {"lib.py": cls + "\n\n" + MOVE_PY})
    doc = run_json(work, "--no-update", "HEAD~1..HEAD")
    assert [e["text"] for e in doc["mechanical"]] == [
        "Box moved (no content change)"]


def test_moved_markdown_section_is_reported(tmp_path):
    work = _tiny_repo(tmp_path, {"README.md": MOVE_MD})
    head, rest = MOVE_MD.split("## Install")
    install, usage = rest.split("## Usage")
    _commit(work, {"README.md": head + "## Usage" + usage.rstrip("\n")
                   + "\n\n## Install" + install.rstrip("\n") + "\n"})
    doc = run_json(work, "--no-update", "HEAD~1..HEAD")
    assert [e["text"] for e in doc["docs"]] == ["~ Usage (section moved)"]


def test_changed_file_with_no_entry_still_gets_a_line(tmp_path):
    """A real diff must never summarize as nothing: an added import that
    nothing uses yet changes no symbol and no module-level statement."""
    work = _tiny_repo(tmp_path, {"lib.py": MOVE_PY})
    _commit(work, {"lib.py": "import os\n" + MOVE_PY})
    doc = run_json(work, "--no-update", "HEAD~1..HEAD")
    texts = [e["text"] for sec in ("api", "behavior", "docs", "removed",
                                   "tests", "mechanical") for e in doc[sec]]
    assert texts == ["~ changed outside every analyzed symbol (imports, "
                     "comments or blank lines)"]


DECO_PY = ('import functools\n'
           '\n'
           '\n'
           'def alpha(x):\n'
           '    """Doc."""\n'
           '    return x + 1\n'
           '\n'
           '\n'
           'def beta(y, z=2):\n'
           '    return y * z\n'
           '\n'
           '\n'
           'class Outer:\n'
           '    class Inner:\n'
           '        def m(self, a):\n'
           '            return a\n'
           '\n'
           '    def run(self):\n'
           '        return 2\n')


def _deco_change(tmp_path, old, new):
    work = _tiny_repo(tmp_path, {"lib.py": DECO_PY})
    _commit(work, {"lib.py": DECO_PY.replace(old, new)})
    return run_json(work, "--no-update", "HEAD~1..HEAD")


def test_added_decorator_is_attributed_to_its_function(tmp_path):
    """The decorator line sat above the `def`, outside every span, and read
    as `module-level code changed`."""
    doc = _deco_change(tmp_path, "def beta(",
                       "@functools.lru_cache\ndef beta(")
    assert [(e["text"], e["line"]) for e in doc["api"]] == [
        ("~ beta()  decorator added: @functools.lru_cache", 9)]
    assert doc["behavior"] == []


def test_nested_class_method_signature_is_an_api_change(tmp_path):
    """`Outer.Inner.m` is not extracted, so its signature change read as
    `~ Outer  body changed`, the same line as a body-only edit."""
    doc = _deco_change(tmp_path, "def m(self, a):", "def m(self, a, b=0):")
    assert [e["text"] for e in doc["api"]] == [
        "~ Outer.Inner.m()  def m(self, a): → def m(self, a, b=0):"]
    assert doc["behavior"] == []
    assert any("public API" in str(f) for f in doc["risk_flags"])


def test_nested_class_method_body_edit_names_the_method(tmp_path):
    doc = _deco_change(tmp_path, "            return a\n",
                       "            return a * 2\n")
    assert [(e["text"], e["line"]) for e in doc["behavior"]] == [
        ("~ Outer.Inner.m()  body changed", 15)]
    assert doc["api"] == []


def test_nested_method_added_is_listed(tmp_path):
    doc = _deco_change(tmp_path, "            return a\n",
                       "            return a\n\n"
                       "        def n(self):\n            return 0\n")
    assert [e["text"] for e in doc["api"]] == [
        "+ Outer.Inner.n() (method)"]
    assert doc["behavior"] == []


def test_blob_reads_are_batched_not_one_spawn_per_file(tmp_path,
                                                       monkeypatch, capsys):
    """One `git show` per file side was 3000 spawns on a 1500-file diff
    (~3.5 minutes on Windows). The git process count must not grow with
    the number of files."""
    files = {"p%02d/m.py" % i: "def f(x):\n    return x + %d\n" % i
             for i in range(40)}
    files["sp ace ü.py"] = "def g():\r\n    return 1\r\n"
    work = _tiny_repo(tmp_path, files)
    _commit(work, {rel: text.replace("return", "return -")
                   for rel, text in files.items()})
    calls = []
    real = subprocess.run

    def spy(argv, *a, **kw):
        calls.append(argv)
        return real(argv, *a, **kw)

    monkeypatch.setattr(codediff.subprocess, "run", spy)
    monkeypatch.chdir(work)
    assert codediff.main(["--no-update", "--json", "HEAD~1..HEAD"]) == 0
    doc = json.loads(capsys.readouterr().out)
    git_calls = [c for c in calls if c and c[0] == "git"]
    assert not any("show" in c for c in git_calls)
    assert len(git_calls) <= 8, git_calls
    texts = {e["path"]: e["text"] for e in doc["behavior"]}
    assert len(texts) == 41
    assert texts["sp ace ü.py"] == "~ g()  body changed"


def test_read_blobs_marks_missing_specs_empty(tmp_path, monkeypatch):
    work = _tiny_repo(tmp_path, {"a.py": "x = 1\n"})
    monkeypatch.chdir(work)
    blobs = codediff._read_blobs(["HEAD:a.py", "HEAD:nope.py", ":a.py",
                                  "HEAD:a.py"])
    assert blobs == {"HEAD:a.py": "x = 1\n", "HEAD:nope.py": "",
                     ":a.py": "x = 1\n"}


# ------------------------------------------------------ wave-3 papercuts

def test_docstring_only_edit_is_mechanical(tmp_path):
    """A docstring edit was filed under Behavior changes: a false positive
    for the reviewer scanning that section."""
    v1 = 'def alpha():\n    """Doc."""\n    return 1\n'
    work = _mini_repo(tmp_path, {"lib.py": v1})
    write(work, "lib.py", v1.replace("Doc.", "Better doc."))
    doc = run_json(work, "--no-update")
    assert doc["behavior"] == []
    assert [e["text"] for e in doc["mechanical"]] == [
        "~ alpha()  docstring changed"]


def test_docstring_plus_code_edit_stays_behavior(tmp_path):
    v1 = 'def alpha():\n    """Doc."""\n    return 1\n'
    work = _mini_repo(tmp_path, {"lib.py": v1})
    write(work, "lib.py", v1.replace("Doc.", "New.").replace("1", "2"))
    doc = run_json(work, "--no-update")
    assert [e["text"] for e in doc["behavior"]] == [
        '~ alpha()  "Doc." → "New.", 1 → 2']
    assert doc["mechanical"] == []


def test_budget_ladder_keeps_a_head_of_each_section(tmp_path):
    """Every rung before counts-only listed every entry, so a large diff
    went straight to bare counts: ~3% of the budget, no path:line."""
    work = _mini_repo(tmp_path, {"m%03d.py" % i: "x = 1\n"
                                 for i in range(150)})
    for i in range(150):
        write(work, "m%03d.py" % i,
              "x = 1\n\n\ndef f%03d():\n    return %d\n" % (i, i))
    proc = run(work, "--no-update", "--max-tokens", "600")
    assert proc.returncode == 0, proc.stderr
    assert est_tokens(proc.stdout) <= 600
    assert "m000.py:4" in proc.stdout
    m = re.search(r"\(reduced for --max-tokens: first (\d+) entries per "
                  r"section\)", proc.stdout)
    assert m, proc.stdout
    k = int(m.group(1))
    assert "  (… %d more)" % (150 - k) in proc.stdout
    assert est_tokens(proc.stdout) > 400       # the budget is used
    # far too small for any head: the counts-only floor, still announced
    tiny = run(work, "--no-update", "--max-tokens", "20").stdout
    assert "per-section counts only" in tiny


def test_unborn_repo_diffs_against_the_empty_tree(tmp_path):
    work = tmp_path / "x"
    work.mkdir()
    g(work, "init", "-b", "main")
    write(work, "a.py", "def a():\n    pass\n")
    proc = run(work, "--no-update")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith(
        "codediff: working tree vs empty tree (no commits yet) (1 file)")
    assert "+ a() (func)  a.py:1" in proc.stdout
    g(work, "add", "a.py")
    proc = run(work, "--no-update", "--staged")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.startswith("codediff: staged vs empty tree")
    proc = run(work, "--no-update", "HEAD")
    assert proc.returncode == 2
    assert proc.stderr.startswith("codediff: no commits yet; HEAD names "
                                  "nothing")


@pytest.mark.parametrize("value", ["0", "false", "off", "no", ""])
def test_ceiling_off_values_keep_the_ceiling(monkeypatch, value):
    """`=0` used to lift the ceiling: any non-empty string was truthy."""
    monkeypatch.delenv("GIT_CEILING_DIRECTORIES", raising=False)
    monkeypatch.setenv("CODEDIFF_NO_CEILING", value)
    assert codediff._git_env()["GIT_CEILING_DIRECTORIES"] == \
        os.path.expanduser("~")


def test_ceiling_refusal_names_the_escape_hatch(tmp_path):
    """A repo at $HOME is the one case the ceiling excludes; git's own
    "not a git repository" was false there and pointed nowhere."""
    home = tmp_path / "home"
    (home / "sub").mkdir(parents=True)
    g(home, "init", "-b", "main")
    env = dict(os.environ, HOME=str(home), USERPROFILE=str(home),
               PYTHONIOENCODING="utf-8", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
    env.pop("GIT_CEILING_DIRECTORIES", None)
    env.pop("CODEDIFF_NO_CEILING", None)
    proc = subprocess.run([sys.executable, CODEDIFF, "--no-update"],
                          cwd=str(home / "sub"), capture_output=True,
                          text=True, encoding="utf-8", env=env)
    assert proc.returncode == 2
    assert "set CODEDIFF_NO_CEILING=1" in proc.stderr
