import os
import re
import subprocess
import sys

import pytest

import repomap

REPOMAP = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "repomap.py")
REPO = os.path.join(os.path.dirname(__file__), "fixtures", "repo")
PREFIX = ""   # outline paths are relative to DIR

_LINECACHE = {}


def lineno(rel, needle, nth=1):
    """1-indexed line of the nth occurrence of needle in a fixture file."""
    path = os.path.join(REPO, rel.replace("/", os.sep))
    if path not in _LINECACHE:
        with open(path, encoding="utf-8") as fh:
            _LINECACHE[path] = fh.read().splitlines()
    hits = [i for i, l in enumerate(_LINECACHE[path], 1) if needle in l]
    return hits[nth - 1]


def run(argv, capsys):
    code = repomap.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def full(capsys, *extra):
    code, out, err = run([REPO, *extra], capsys)
    assert code == 0, err
    return out


def sym_line(rel, needle, rest):
    return "  %s%s:%d %s" % (PREFIX, rel, lineno(rel, needle), rest)


def ref_headers(out):
    """File-outline header paths in output order."""
    return [l.split("  [refs")[0] for l in out.splitlines()
            if re.match(r"^\S.*  \[refs \d+(?:, \w+)?\](  \(\d+ symbols?\))?$",
                        l)]


def est(out):
    return len(out.rstrip("\n").encode("utf-8")) // 4 + 1


# ----------------------------------------------------------------- pruning

def test_tree_prunes_vendored_and_generated_dirs(capsys):
    out = full(capsys)
    for absent in ("node_modules", "dist", "__pycache__", "hidden",
                   "bundled", "pyc"):
        assert absent not in out
    assert "README.md" in out


def test_gitignore_entries_pruned(capsys):
    out = full(capsys)
    assert "generated" not in out
    assert "generated_fn" not in out
    assert "secret.txt" not in out


# -------------------------------------------------------------- extraction

def test_python_outline(capsys):
    out = full(capsys)
    assert sym_line("src/app.py", "class App", "class App(Base) — Run the "
                    "app.") in out
    assert sym_line("src/app.py", "def main", "def main(argv) — Entry "
                    "point.") in out
    assert "def start" not in out  # methods are not top-level


def test_ts_outline(capsys):
    out = full(capsys)
    assert sym_line("web/index.ts", "export function mount",
                    "export function mount(el: Element): void — Mount the "
                    "view onto an element.") in out
    assert sym_line("web/index.ts", "export class View",
                    "export class View") in out
    assert sym_line("web/index.ts", "export const handler",
                    "export const handler = (ev: Event): void") in out
    assert "draw" not in "\n".join(
        l for l in out.splitlines() if ":" in l and "index.ts:" in l)


def test_go_outline(capsys):
    out = full(capsys)
    assert sym_line("go/server.go", "type Config struct",
                    "type Config struct — Config holds settings.") in out
    assert sym_line("go/server.go", "func (c *Config) Load",
                    "func (c *Config) Load(path string) error — Load reads "
                    "settings from a file.") in out
    assert sym_line("go/server.go", "func Serve",
                    "func Serve(addr string) error — Serve starts "
                    "listening.") in out


def test_rust_outline(capsys):
    out = full(capsys)
    assert sym_line("rust/lib.rs", "pub struct Point",
                    "pub struct Point — A point in 2-D space.") in out
    assert sym_line("rust/lib.rs", "impl Point", "impl Point") in out
    assert sym_line("rust/lib.rs", "pub trait Shape",
                    "pub trait Shape — Common shape behaviour.") in out
    assert sym_line("rust/lib.rs", "pub fn combine",
                    "pub fn combine(a: i32, b: i32) -> i32 — Sums two "
                    "numbers.") in out
    assert "origin" not in out  # impl methods are not top-level


def test_c_outline(capsys):
    out = full(capsys)
    assert sym_line("cpp/core.c", "#define MAX_LEN",
                    "#define MAX_LEN 128") in out
    assert sym_line("cpp/core.c", "struct Buffer",
                    "struct Buffer — A growable byte buffer.") in out
    assert sym_line("cpp/core.c", "void free_buffer",
                    "void free_buffer(char *buf) — Frees the buffer "
                    "storage.") in out
    assert sym_line("cpp/core.c", "int run_core",
                    "int run_core(int level)") in out


def test_fallback_outline_for_unsupported_language(capsys):
    out = full(capsys)
    assert sym_line("misc/tool.lua", "function greet",
                    "function greet(name) — Greets by name.") in out


# ----------------------------------------------------------------- ranking

def test_files_ordered_by_reference_count(capsys):
    out = full(capsys)
    headers = ref_headers(out)
    assert headers[0] == PREFIX + "src/util.py"   # referenced by app.py
    assert headers[1] == PREFIX + "src/app.py"    # referenced by index.ts
    rest = headers[2:]
    assert rest == sorted(rest)  # zero-ref ties break by path


def test_output_is_deterministic(capsys):
    assert full(capsys) == full(capsys)


def test_ranking_labeled_heuristic(capsys):
    assert "(ranking: heuristic" in full(capsys)


# ------------------------------------------------------------------- focus

def test_focus_narrows_to_subtree(capsys):
    out = full(capsys, "--focus", "web")
    headers = ref_headers(out)
    assert headers[0] == PREFIX + "web/index.ts"
    # focus file keeps full detail
    assert "export function mount(el: Element): void" in out
    # every other file collapses to its header line — no symbols at all
    assert "def parse(text)" not in out
    assert sym_line("src/util.py", "def parse", "func parse") not in out
    assert PREFIX + "src/util.py" + "  [refs " in out
    assert "symbols)" in out
    assert "collapsed to one line" in out


def test_test_function_runs_collapse_to_a_count(capsys, tmp_path):
    """A well-tested file should not cost more to map than a bare one."""
    (tmp_path / "test_suite.py").write_text(
        "def helper():\n    pass\n\n"
        + "".join("def test_case_%d():\n    pass\n\n" % i for i in range(12)),
        encoding="utf-8")
    code, out, err = run([str(tmp_path)], capsys)
    assert code == 0, err
    assert "12 test functions (test_case_0 …)" in out
    for i in range(1, 12):
        assert "test_case_%d" % i not in out
    assert "def helper()" in out          # non-test symbols still listed


def test_short_test_runs_are_left_alone(capsys, tmp_path):
    (tmp_path / "test_pair.py").write_text(
        "def test_a():\n    pass\n\ndef test_b():\n    pass\n",
        encoding="utf-8")
    code, out, err = run([str(tmp_path)], capsys)
    assert code == 0, err
    assert "test_a" in out and "test_b" in out
    assert "test functions" not in out


def test_focus_missing_path_errors(capsys):
    code, out, err = run([REPO, "--focus", "nope/nowhere"], capsys)
    assert code == 2
    assert "--focus path not found" in err


# ------------------------------------------------------------- token budget

def test_budget_drops_low_rank_files_first(capsys):
    out = full(capsys)
    budget = est(out) - 5
    capped = full(capsys, "--max-tokens", str(budget))
    assert est(capped) <= budget
    assert "outlines dropped for --max-tokens" in capped
    headers = ref_headers(capped)
    assert headers[0] == PREFIX + "src/util.py"       # top rank survives
    assert "def parse(text)" in capped                # signatures survive


def test_budget_degrades_in_order_and_stays_within(capsys):
    out = full(capsys)
    stages = []
    for budget in range(est(out) + 20, 90, -20):
        capped = full(capsys, "--max-tokens", str(budget))
        assert est(capped) <= budget
        if "signatures dropped" in capped:
            stage = "names"
            assert "def parse(text)" not in capped
            assert re.search(r"src/util\.py:\d+ func parse", capped)
        elif "tree only" in capped:
            stage = "tree"
            assert not ref_headers(capped)
        elif "outlines dropped" in capped:
            stage = "drop"
        else:
            stage = "full"
        stages.append(stage)
    order = ["full", "drop", "names", "tree"]
    ranks = [order.index(s) for s in stages]
    assert ranks == sorted(ranks)          # detail only ever decreases
    assert set(stages) >= {"drop", "names", "tree"}


def test_budget_never_truncates_mid_entry(capsys):
    sym = re.compile(r"^  \S+:\d+ \S.*$")
    for budget in (400, 250, 150, 100):
        capped = full(capsys, "--max-tokens", str(budget))
        for line in capped.splitlines():
            if line.startswith("  ") and re.match(r"^  \S+:\d+", line):
                assert sym.match(line), line


def test_tree_only_keeps_tree(capsys):
    capped = full(capsys, "--max-tokens", "110")
    assert "tree only" in capped
    assert "util.py" in capped
    assert "[refs" not in capped


# ------------------------------------------------------------------ errors

def test_missing_dir_errors(capsys):
    code, out, err = run([os.path.join(REPO, "no_such_dir")], capsys)
    assert code == 2
    assert "not a directory" in err


# --------------------------------------------------------------- encoding

def test_non_ascii_content_survives_a_cp1252_console(tmp_path):
    """Docstrings echoed into an outline must round-trip byte-for-byte; a
    mangled line copied back into an Edit is a silent corruption. In-process
    capsys can't see this — pytest's capture replaces sys.stdout with a
    stream reconfigure() does not apply to — so run the CLI for real."""
    (tmp_path / "probe.py").write_text(
        'def f():\n    """Map file\u2192keys \u2014 one way."""\n    return 1\n',
        encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="cp1252")
    proc = subprocess.run([sys.executable, REPOMAP, str(tmp_path)],
                          capture_output=True, env=env)
    assert proc.returncode == 0, proc.stderr
    assert "\u2014".encode("utf-8") in proc.stdout
    assert "\u2192".encode("utf-8") in proc.stdout
    assert b"?" not in proc.stdout


# ------------------------------------------- default token cap (ADR-007)

def _wide_repo(tmp_path, dirs=12, files=8, funcs=12):
    for d in range(dirs):
        sub = tmp_path / ("pkg%02d" % d)
        sub.mkdir()
        for f in range(files):
            (sub / ("mod%d.py" % f)).write_text(
                "\n".join("def func_%d_%d_%d(alpha, beta, gamma):\n"
                          "    return %d" % (d, f, i, i)
                          for i in range(funcs)), encoding="utf-8")
    return str(tmp_path)


def test_default_max_tokens_is_on():
    assert repomap.DEFAULT_MAX_TOKENS > 0


def test_default_budget_caps_a_large_map(tmp_path, capsys):
    """Orientation is read at the start of a task, when context is most
    valuable - the worst moment to emit an unbounded map."""
    where = _wide_repo(tmp_path)
    code, out, err = run([where], capsys)
    assert code == 0, err
    assert est(out) <= repomap.DEFAULT_MAX_TOKENS
    assert "--max-tokens" in out    # and it says what it took away


def test_max_tokens_zero_restores_unbounded_output(tmp_path, capsys):
    where = _wide_repo(tmp_path)
    _, capped, _ = run([where], capsys)
    code, unbounded, err = run([where, "--max-tokens", "0"], capsys)
    assert code == 0, err
    assert len(unbounded) > len(capped)


def test_small_repo_is_untouched_by_the_default(tmp_path, capsys):
    (tmp_path / "only.py").write_text("def f():\n    return 1\n",
                                      encoding="utf-8")
    _, deflt, _ = run([str(tmp_path)], capsys)
    _, unbounded, _ = run([str(tmp_path), "--max-tokens", "0"], capsys)
    assert deflt == unbounded


# ------------------------------------------------ v0.4.0 review fixes

def _pairwise_rank(files):
    """The pre-0.4.0 O(files²) ranking, kept as the reference the
    document-frequency version must reproduce exactly."""
    scores = {}
    for f in files:
        score = 0
        for g in files:
            if g is f:
                continue
            if f["stem"] and f["stem"] in g["tokens"]:
                score += 2
            score += sum(1 for n in f["names"] if n in g["tokens"])
        scores[f["rel"]] = score
    return scores


def test_document_frequency_rank_matches_the_pairwise_scores():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for root in (REPO, os.path.dirname(here)):       # fixture + all tools
        _, files, _ = repomap.scan(root, repomap._load_gitignore(root))
        want = _pairwise_rank(files)
        repomap.rank(files)
        assert {f["rel"]: f["score"] for f in files} == want


def test_wide_flat_directory_fits_the_budget(tmp_path, capsys):
    """Collapsing depth never shrinks a directory's own listing, so a root
    of 3,000 files printed ~12,800 tokens against the 3,000 default."""
    for i in range(3000):
        (tmp_path / ("f_%04d.txt" % i)).write_text("x", encoding="utf-8")
    for budget in (3000, 400, 60):
        code, out, _ = run([str(tmp_path), "--max-tokens", str(budget)],
                           capsys)
        assert code == 0
        lines = out.splitlines()
        if budget >= 400:
            assert repomap._est(lines) <= budget
        else:
            # The floor: header, root, one entry, its count, two notes —
            # constant in the file count (its size is the tmp path's).
            assert len(lines) <= 8
        assert re.search(r"… \(\+\d+ more files\)", out)
        assert "--max-tokens %d)" % budget in lines[-1]


def test_bom_and_conditional_python_defs_are_outlined(tmp_path, capsys):
    (tmp_path / "bom.py").write_bytes(
        b"\xef\xbb\xbfdef first():\n    return 1\n")
    (tmp_path / "cond.py").write_text(
        "import sys\n\nif sys.platform == 'win32':\n"
        "    def helper():\n        return 1\nelse:\n"
        "    def helper():\n        return 2\n\n"
        "try:\n    import tomllib\nexcept ImportError:\n"
        "    def load():\n        return {}\n", encoding="utf-8")
    code, out, _ = run([str(tmp_path), "--max-tokens", "0"], capsys)
    assert code == 0
    assert re.search(r"bom\.py:1 def first\(\)", out)
    assert len(re.findall(r"cond\.py:\d+ def helper\(\)", out)) == 2
    assert re.search(r"cond\.py:13 def load\(\)", out)


def test_ts_decl_after_a_multiline_template_is_top_level(tmp_path, capsys):
    """The line closing a template literal was skipped whole; a `{` after
    the backtick never opened, depth went negative-clamped, and the next
    nested declaration could read as top-level (or the next top-level one
    be missed once depth drifted up)."""
    (tmp_path / "t.ts").write_text(
        "export function first() {\n"
        "  const q = sql(`SELECT *\n"
        "    FROM t`).then((r) => {\n"
        "    return r;\n"
        "  });\n"
        "  function inner() { return q; }\n"   # depth 1, read as 0 before
        "  return inner();\n"
        "}\n"
        "export function second() {\n"
        "  return 2;\n"
        "}\n", encoding="utf-8")
    code, out, _ = run([str(tmp_path), "--max-tokens", "0"], capsys)
    assert code == 0
    assert "inner" not in out
    assert re.search(r"t\.ts:9 export function second\(\)", out)


# ------------------------------------------------ v0.5.0 review fixes

def _mini(tmp_path, files):
    for rel, text in files.items():
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            p.write_bytes(text)
        else:
            p.write_text(text, encoding="utf-8")
    return str(tmp_path)


def test_gitignore_non_utf8_does_not_traceback(tmp_path, capsys):
    root = _mini(tmp_path, {".gitignore": b"# caf\xe9 build output\nbuild/\n",
                            "a.py": "def a():\n    pass\n",
                            "build/b.py": "def b():\n    pass\n"})
    code, out, err = run([root], capsys)
    assert code == 0, err
    assert "b.py" not in out


def test_gitignore_bom_keeps_its_first_rule(tmp_path, capsys):
    root = _mini(tmp_path, {".gitignore": b"\xef\xbb\xbfsecret.py\n",
                            "a.py": "def a():\n    pass\n",
                            "secret.py": "def s():\n    pass\n"})
    out = run([root], capsys)[1]
    assert "secret.py" not in out


def test_focus_with_dot_slash_prefix(tmp_path, capsys, monkeypatch):
    root = _mini(tmp_path, {"pkg/a.py": "def alpha():\n    pass\n",
                            "other/b.py": "def beta():\n    pass\n"})
    monkeypatch.chdir(root)
    plain = run([".", "--focus", "pkg"], capsys)[1]
    dotted = run([".", "--focus", "./pkg"], capsys)[1]
    assert dotted == plain
    assert "pkg/a.py:1 def alpha()" in dotted


def test_fixtures_rank_below_the_code_they_test(tmp_path, capsys):
    family = {"tests/fixtures/%s/mathutil.%s" % (d, ext):
              "def add(a, b):\n    return mathutil_add(a, b)\n"
              for d, ext in (("py", "py"), ("py2", "py"), ("py3", "py"))}
    family.update({
        "pkg/engine.py": "def run():\n    return 1\n",
        "pkg/cli.py": "from engine import run\n\ndef main():\n    run()\n",
    })
    root = _mini(tmp_path, family)
    out = run([root, "--max-tokens", "0"], capsys)[1]
    heads = ref_headers(out)
    assert heads[0].endswith("pkg/engine.py"), heads
    assert any(l.endswith(", fixtures]") for l in out.splitlines())


def test_over_budget_tree_folds_fixture_dirs_and_says_so(tmp_path, capsys,
                                                         monkeypatch):
    files = {"tests/fixtures/f%02d.py" % i: "def f%d():\n    pass\n" % i
             for i in range(40)}
    files["pkg/core.py"] = "def core():\n    pass\n"
    root = _mini(tmp_path, files)
    # Relative root: every outline line repeats the root path, so at this
    # budget the temp dir's length picked the rung (passed on Windows,
    # failed on Linux's shorter /tmp path).
    monkeypatch.chdir(root)
    out = run([".", "--max-tokens", "150"], capsys)[1]
    assert "fixtures/ … (40 files)" in out
    assert "(fixture directories folded for --max-tokens 150)" in out


def test_form_feed_does_not_shift_symbol_lines(tmp_path, capsys):
    root = _mini(tmp_path, {"ff.c": b"int a(void);\n\x0c\nint target(void) {\n"
                                     b"  return 1;\n}\n"})
    out = run([root, "--max-tokens", "0"], capsys)[1]
    assert re.search(r"ff\.c:3 .*target", out), out


def test_stdout_uses_lf_line_endings():
    # Windows text mode wrote CRLF: one uncounted byte per line, so the
    # output overshot --max-tokens and `$(repomap …)` kept a stray CR.
    proc = subprocess.run([sys.executable, REPOMAP, REPO, "--max-tokens", "0"],
                          capture_output=True)
    assert proc.returncode == 0
    assert b"\n" in proc.stdout and b"\r" not in proc.stdout


def test_absolute_dir_gets_the_same_map_as_relative(capsys, monkeypatch):
    # DIR used to prefix every outline line, so an absolute DIR cost ~18
    # tokens per line and got far fewer outlines under the same budget.
    monkeypatch.chdir(os.path.dirname(REPO))
    def both(budget):
        return [run([d, "--max-tokens", budget], capsys)[1]
                for d in ("repo", os.path.abspath("repo"))]
    rel, absolute = both("0")
    assert rel.splitlines()[1:] == absolute.splitlines()[1:]
    rel, absolute = both("300")    # was 7 outlines vs 1
    assert len(ref_headers(absolute)) == len(ref_headers(rel)) == 7


def test_estimate_rounds_up():
    assert repomap._est(["abc"]) == 1      # 4 bytes with the newline
    assert repomap._est(["abcd"]) == 2     # 5 bytes: over one token


def test_subdir_applies_repo_root_gitignore(tmp_path, capsys):
    # `repomap sub` read only sub/.gitignore and mapped sub/out/, which the
    # repo root ignores.
    root = _mini(tmp_path, {".gitignore": "out/\nsub/gen.py\n",
                            "sub/h.py": "def helper():\n    pass\n",
                            "sub/gen.py": "def generated():\n    pass\n",
                            "sub/out/x.py": "def ignored():\n    pass\n"})
    os.mkdir(os.path.join(root, ".git"))
    out = run([os.path.join(root, "sub"), "--max-tokens", "0"], capsys)[1]
    assert "helper" in out
    assert "ignored" not in out and "out/" not in out
    assert "generated" not in out           # anchored rule, relative to root


def test_ancestor_rule_that_ignores_dir_itself_is_dropped(tmp_path, capsys):
    # A default-deny repo above DIR (a home directory versioning only its
    # dotfiles: `/*` plus negations) must not blank the map DIR asked for.
    root = _mini(tmp_path, {".gitignore": "/*\n!/.gitignore\n*.log\n",
                            "work/proj/a.py": "def kept():\n    pass\n",
                            "work/proj/b.log": "x\n"})
    os.mkdir(os.path.join(root, ".git"))
    out = run([os.path.join(root, "work", "proj"), "--max-tokens", "0"],
              capsys)[1]
    assert "kept" in out
    assert "b.log" not in out               # the other rules still apply


def test_focus_absolute_or_other_case_resolves_against_dir(tmp_path, capsys,
                                                           monkeypatch):
    # Both passed the existence check, then matched no file: the focused
    # file was collapsed with everything else and the run exited 0.
    root = _mini(tmp_path, {"src/app.py": "def app_main():\n    pass\n",
                            "sub/h.py": "def helper():\n    pass\n"})
    monkeypatch.chdir(root)
    for focus in (os.path.join(root, "src"), "SRC"):
        if focus == "SRC" and not os.path.exists("SRC"):
            continue     # case-sensitive filesystem: a real miss
        out = run([".", "--focus", focus, "--max-tokens", "0"], capsys)[1]
        assert "src/app.py:1 def app_main()" in out, focus
        assert "1 file outside --focus src collapsed" in out, focus


def test_focus_outside_dir_is_an_error(tmp_path, capsys):
    root = _mini(tmp_path, {"in/a.py": "def a():\n    pass\n",
                            "out/b.py": "def b():\n    pass\n"})
    code, _, err = run([os.path.join(root, "in"), "--focus",
                        os.path.join(root, "out")], capsys)
    assert code == 2 and "outside" in err


def test_ts_regex_literal_brace_does_not_hide_later_symbols(tmp_path, capsys):
    # The `{` inside `/[{]/` was counted as code: depth stayed 1 and every
    # later top-level declaration was lost.
    root = _mini(tmp_path, {"t.ts": "export function first() {}\n"
                                    "const r = /[{]/;\n"
                                    "const s = text.replace(/\\{/g, '');\n"
                                    "export function third() {}\n"
                                    "const half = total / 2 / 3;\n"
                                    "export function fourth() {}\n"})
    out = run([root, "--max-tokens", "0"], capsys)[1]
    for name in ("first", "third", "fourth"):
        assert "function %s()" % name in out, out


def test_ts_division_after_a_literal_is_not_a_regex(tmp_path, capsys):
    # `"8" / 2 }; c = 1 / 3` read `/ 2 }; c = 1 /` as a regex: the `}` was
    # dropped, the depth stayed 1, and the next function was hidden.
    root = _mini(tmp_path, {"t.ts": "export const o = {a: 1,\n"
                                    '  b: "8" / 2 }; const c = 1 / 3;\n'
                                    "export function shown() {}\n"})
    out = run([root, "--max-tokens", "0"], capsys)[1]
    assert "function shown()" in out, out


def test_c_scanner_keeps_division_braces(tmp_path, capsys):
    # Regex literals are a JS/TS rule; C's scanner is unchanged.
    root = _mini(tmp_path, {"m.c": "int f(int a) { return a / 2; }\n"
                                   "int g(void) {\n  return 1;\n}\n"})
    out = run([root, "--max-tokens", "0"], capsys)[1]
    assert "m.c:1" in out and "m.c:2" in out


def test_negative_max_tokens_is_refused(tmp_path, capsys):
    """-1 used to mean unbounded and silently lifted the cap (v0.6.4)."""
    with pytest.raises(SystemExit) as exc:
        repomap.main([str(tmp_path), "--max-tokens", "-1"])
    assert exc.value.code == 2
    assert "must be >= 0" in capsys.readouterr().err
