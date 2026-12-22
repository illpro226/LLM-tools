import json
import os
import re
import shutil
import subprocess
import sys

import pytest

import sgrep

FIX = os.path.join(os.path.dirname(__file__), "fixtures")
TREE = os.path.join(FIX, "tree")
SGREP = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sgrep.py")

RG = shutil.which("rg") or (
    os.environ.get("SGREP_RG")
    if os.path.exists(os.environ.get("SGREP_RG", "")) else None)

needs_rg = pytest.mark.skipif(RG is None, reason="ripgrep not installed")


def canned(name):
    with open(os.path.join(FIX, "rg-output", name), encoding="utf-8") as fh:
        return sgrep.parse_stream(fh)


def by_suffix(files, suffix):
    return next(p for p in files if p.replace("\\", "/").endswith(suffix))


def run(argv, capsys):
    code = sgrep.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def rg_args(*extra):
    return ["--rg", RG, "needle", TREE, *extra]


DEFAULTS = sgrep.load_config.__defaults__  # none; convenience below


def default_conf():
    return dict(sgrep.DEFAULT_WEIGHTS), {"generated": [], "tests": []}


# ----------------------------------------------------------------- parsing

def test_parse_canned_stream_counts_and_texts():
    files = canned("basic.jsonl")
    counts = {p.replace("\\", "/").split("tree/")[1]: files[p]["count"]
              for p in files}
    assert counts == {"src/auth.py": 9, "src/core.py": 4,
                      "tests/test_core.py": 5, "generated/bundle.min.js": 12}
    auth = files[by_suffix(files, "src/auth.py")]
    assert auth["matches"][0] == (4, "def setup_needle():")


def test_parse_is_incremental():
    """The parser accepts any line iterable — no full-buffer requirement."""
    path = os.path.join(FIX, "rg-output", "basic.jsonl")

    def one_at_a_time():
        with open(path, encoding="utf-8") as fh:
            yield from fh

    files = sgrep.parse_stream(one_at_a_time())
    assert len(files) == 4


def test_parse_normalizes_backslash_paths():
    """rg echoes the separator it was given; sgrep must not.

    A directory search on Windows yields `dir\\file.py` while naming the
    same file yields `dir/file.py`, so one run could print both forms for
    one file. Paths are reference values (INVARIANTS: every claim line is
    followable with xread) and must compare equal across calls.
    """
    events = [
        json.dumps({"type": "match", "data": {
            "path": {"text": r"src\auth.py"},
            "lines": {"text": "needle\n"}, "line_number": 4}}),
        json.dumps({"type": "match", "data": {
            "path": {"text": "src/auth.py"},
            "lines": {"text": "needle\n"}, "line_number": 9}}),
    ]
    files = sgrep.parse_stream(events)
    assert list(files) == ["src/auth.py"]
    assert files["src/auth.py"]["count"] == 2


def test_parse_context_events():
    files = canned("context.jsonl")
    entry = files[by_suffix(files, "src/core.py")]
    assert entry["count"] == 4
    assert entry["contexts"]  # -C 1 produced context lines


# ------------------------------------------------------ dedupe and select

def test_over_five_matches_shows_three_distinct_plus_note():
    files = canned("basic.jsonl")
    auth = files[by_suffix(files, "src/auth.py")]
    shown, hidden = sgrep.select_matches(auth, cap=None)
    assert len(shown) == 3
    assert hidden == 6
    texts = [t for _, t in shown]
    # one representative per normalized cluster — not three needle_calls
    assert sum("needle_call" in t for t in texts) == 1
    assert "def setup_needle():" in texts


_JSON_KEYS = [
    '"tengu_chrome_install_upsell": true,',
    '"tengu_cowork_chrome_automode_default": true,',
    '"tengu_chrome_auto_enable": true,',
    '"cachedChromeExtensionInstalled": true,',
    '"claudeInChromeDefaultEnabled": false,',
    '"hasCompletedClaudeInChromeOnboarding": true,',
]


def _entry(texts):
    return {"count": len(texts), "contexts": {},
            "matches": [(i + 1, t) for i, t in enumerate(texts)]}


def test_distinct_lines_are_never_collapsed_as_similar():
    """Regression: 6 distinct JSON keys showed 3 + "(+3 more similar)",
    hiding the one key the search was for."""
    shown, hidden = sgrep.select_matches(_entry(_JSON_KEYS), cap=None)
    assert hidden == 0
    assert '"claudeInChromeDefaultEnabled": false,' in [t for _, t in shown]


def test_budget_capped_footer_admits_hidden_lines_are_distinct():
    files = {"cfg.json": _entry(_JSON_KEYS)}
    lines = _render(files, cap=3)
    assert "(+3 more, 3 distinct)" in lines
    assert not any("similar" in l for l in lines)
    assert sum("--no-collapse" in l for l in lines) == 1  # hint once, not per file


def test_five_or_fewer_shows_all():
    files = canned("basic.jsonl")
    core = files[by_suffix(files, "src/core.py")]
    shown, hidden = sgrep.select_matches(core, cap=None)
    assert len(shown) == 4
    assert hidden == 0


def test_no_collapse_shows_every_match_in_line_order():
    """"Edit each of these" needs the full list, not a representative."""
    files = canned("basic.jsonl")
    auth = files[by_suffix(files, "src/auth.py")]
    shown, hidden = sgrep.select_matches(auth, cap=None, no_collapse=True)
    assert len(shown) == auth["count"] == 9
    assert hidden == 0
    assert [line for line, _ in shown] == sorted(line for line, _ in shown)
    assert sum("needle_call" in t for _, t in shown) == 7  # collapsed to 1


def test_no_collapse_stays_bounded_by_max_tokens():
    """--no-collapse widens the default, it does not defeat the budget."""
    files = canned("basic.jsonl")
    ranked = sgrep.rank(files, *default_conf())
    lines = sgrep.apply_budget(ranked, files,
                               _Args(max_tokens=60, no_collapse=True))
    assert sgrep._tokens_of(lines) <= 60
    assert any("--no-collapse capped at" in ln for ln in lines)


def test_normalize_clusters_digit_variants():
    assert sgrep.normalize("  needle_call(12)") == sgrep.normalize(
        "needle_call(99)   ")
    assert sgrep.normalize("alpha") != sgrep.normalize("beta")


# ----------------------------------------------------------------- ranking

def test_rank_prefers_src_over_tests_over_generated():
    files = canned("basic.jsonl")
    weights, extra = default_conf()
    ranked = [p.replace("\\", "/").split("tree/")[1]
              for p in sgrep.rank(files, weights, extra)]
    assert ranked == ["src/auth.py", "src/core.py", "tests/test_core.py",
                      "generated/bundle.min.js"]


def test_rank_config_override_changes_order(tmp_path):
    conf = tmp_path / "sgrep.toml"
    conf.write_text("[weights]\ntests = 3.0\n")
    weights, extra = sgrep.load_config(str(conf))
    files = canned("basic.jsonl")
    ranked = sgrep.rank(files, weights, extra)
    assert ranked[0].replace("\\", "/").endswith("tests/test_core.py")


def test_config_extra_class_patterns(tmp_path):
    conf = tmp_path / "sgrep.toml"
    conf.write_text('[classes]\ngenerated = ["*/auth.py"]\n')
    weights, extra = sgrep.load_config(str(conf))
    assert sgrep.classify("tree/src/auth.py", extra) == "generated"


def test_config_rejects_unknown_class(tmp_path):
    conf = tmp_path / "sgrep.toml"
    conf.write_text("[weights]\nbogus = 9.0\n")
    with pytest.raises(sgrep.SgrepError):
        sgrep.load_config(str(conf))


def test_classify_builtins():
    _, extra = default_conf()
    assert sgrep.classify("src/app/main.py", extra) == "src"
    assert sgrep.classify("tests/test_main.py", extra) == "tests"
    assert sgrep.classify("src/app/main.spec.ts", extra) == "tests"
    assert sgrep.classify("node_modules/x/index.js", extra) == "generated"
    assert sgrep.classify("assets/app.min.js", extra) == "generated"


# --------------------------------------------------------------- rendering

def _render(files, **kw):
    weights, extra = default_conf()
    ranked = sgrep.rank(files, weights, extra)
    defaults = dict(ctx_radius=0, cap=None, nfiles=len(ranked),
                    counts_only=False, files_only=False)
    defaults.update(kw)
    return sgrep.render(ranked, files, **defaults)


def test_render_grouped_with_headers_and_note():
    files = canned("basic.jsonl")
    lines = _render(files)
    auth = by_suffix(files, "src/auth.py")
    assert lines[0] == "== %s (9 matches) ==" % auth
    assert "%s:4: def setup_needle():" % auth in lines
    assert "(+6 more similar)" in lines
    joined = "\n".join(lines)
    assert joined.index("auth.py") < joined.index("core.py")


def test_render_files_only_and_counts_only():
    files = canned("basic.jsonl")
    fo = _render(files, files_only=True)
    assert len(fo) == 4
    assert fo[0].replace("\\", "/").endswith("src/auth.py")
    co = _render(files, counts_only=True)
    assert len(co) == 5
    assert co[0].split()[0] == "9"
    assert co[-1] == "total: 30 matches in 4 files"


# ------------------------------------------------------------- token cap

class _Args:
    def __init__(self, **kw):
        self.context = kw.get("context", 0)
        self.max_tokens = kw.get("max_tokens", 0)
        self.counts_only = False
        self.files_only = False
        self.no_collapse = kw.get("no_collapse", False)


def test_budget_reduces_context_first():
    files = canned("context.jsonl")
    weights, extra = default_conf()
    ranked = sgrep.rank(files, weights, extra)
    full = sgrep.apply_budget(ranked, files, _Args(context=1))
    assert any(":  " not in l and l.rstrip().endswith("-") or "- " in l
               for l in full if ":" in l)  # context lines present (dash form)
    n_ctx_full = sum(1 for l in full if "- " in l and ": " not in l)
    assert n_ctx_full > 0
    tight = sgrep.apply_budget(ranked, files,
                               _Args(context=1,
                                     max_tokens=sgrep._tokens_of(full) - 1))
    n_ctx_tight = sum(1 for l in tight if "- " in l and ": " not in l)
    assert n_ctx_tight < n_ctx_full          # context went first
    assert any(": " in l for l in tight)      # matches survived


def test_budget_then_matches_per_file_then_files():
    files = canned("basic.jsonl")
    weights, extra = default_conf()
    ranked = sgrep.rank(files, weights, extra)
    full = sgrep.apply_budget(ranked, files, _Args())
    budgets = []
    b = sgrep._tokens_of(full)
    while b > 32:  # below ~32 tokens no output can satisfy the budget
        b = b * 2 // 3
        budgets.append(max(b, 32))
    prev_headers = len(ranked) + 1
    for b in budgets:
        lines = sgrep.apply_budget(ranked, files, _Args(max_tokens=b))
        assert sgrep._tokens_of(lines) <= b
        headers = sum(1 for l in lines if l.startswith("== "))
        assert headers <= prev_headers or headers == 0
        prev_headers = max(headers, 1)
    # at a tiny budget output converges toward counts, floored at two lines
    tiny = sgrep.apply_budget(ranked, files, _Args(max_tokens=20))
    assert len(tiny) == 2
    assert "elided" in tiny[-1]


def test_budget_dropped_files_note():
    files = canned("basic.jsonl")
    weights, extra = default_conf()
    ranked = sgrep.rank(files, weights, extra)
    lines = sgrep.render(ranked, files, 0, None, 2, False, False)
    assert lines[-1] == "(+2 more files with 17 matches)"


# --------------------------------------------------------------- CLI / rg

def test_missing_ripgrep_is_clear_error(capsys):
    code, out, err = run(["--rg", "no-such-rg-binary-xyz", "pattern"], capsys)
    assert code == 2
    assert out == ""
    assert "ripgrep not found" in err and "install" in err


@needs_rg
def test_cli_end_to_end_ranked_digest(capsys):
    code, out, _ = run(rg_args(), capsys)
    assert code == 0
    lines = out.splitlines()
    assert lines[0].startswith("== ") and "auth.py (9 matches)" in lines[0]
    assert "(+6 more similar)" in out
    joined = out.replace("\\", "/")
    assert joined.index("src/auth.py") < joined.index("src/core.py")
    assert joined.index("tests/test_core.py") < joined.index("bundle.min.js")


@needs_rg
def test_cli_files_only_and_counts_only(capsys):
    code, out, _ = run(rg_args("--files-only"), capsys)
    assert code == 0
    assert len(out.splitlines()) == 4
    code, out, _ = run(rg_args("--counts-only"), capsys)
    assert code == 0
    assert out.splitlines()[-1] == "total: 30 matches in 4 files"


@needs_rg
def test_cli_no_matches_exits_one(capsys):
    code, out, _ = run(["--rg", RG, "zz-no-such-pattern-zz", TREE], capsys)
    assert code == 1
    assert out == ""


@needs_rg
def test_cli_bad_pattern_exits_two(capsys):
    code, _, err = run(["--rg", RG, "unclosed(paren", TREE], capsys)
    assert code == 2
    assert "rg failed" in err


@needs_rg
def test_cli_deterministic(capsys):
    _, out1, _ = run(rg_args(), capsys)
    _, out2, _ = run(rg_args(), capsys)
    assert out1 == out2


# --------------------------------------------------------------- encoding

EM_DASH = "\u2014"


def utf8_probe(tmp_path, text):
    """A file whose content the console encoding cannot represent."""
    p = tmp_path / "probe.txt"
    p.write_text(text, encoding="utf-8")
    return p


def run_bytes(argv, cwd, encoding="cp1252"):
    """Subprocess with a non-UTF-8 stdio encoding forced, capturing raw bytes.
    In-process capsys can't see this: pytest's capture replaces sys.stdout
    with a stream reconfigure() does not apply to."""
    env = dict(os.environ, PYTHONIOENCODING=encoding)
    proc = subprocess.run([sys.executable, SGREP, *argv], cwd=str(cwd),
                          capture_output=True, env=env)
    return proc.returncode, proc.stdout


@needs_rg
def test_non_ascii_content_survives_a_cp1252_console(tmp_path):
    """A mangled line copied back into an Edit is a silent corruption, so
    matched content must round-trip byte-for-byte."""
    utf8_probe(tmp_path, "needle a %s here\n" % EM_DASH)
    code, out = run_bytes(["--rg", RG, "needle", "probe.txt"], tmp_path)
    assert code == 0
    assert EM_DASH.encode("utf-8") in out
    assert b"?" not in out


# ------------------------------------------------ default budget (ADR-005)

def _wide_tree(tmp_path, nfiles=40, matches=3, filler=12):
    """Many files, few distinct matches each, distinct surrounding text -
    so nothing is collapsed by the per-file representative logic and the
    budget ladder is what decides the size."""
    for i in range(nfiles):
        lines = []
        for m in range(matches):
            lines += ["pad %d %d %d" % (i, m, k) for k in range(filler)]
            lines.append("needle unique %d %d" % (i, m))
        (tmp_path / ("f%02d.py" % i)).write_text(
            "\n".join(lines), encoding="utf-8")


def test_default_max_tokens_is_on():
    """The ladder must engage without being asked for: an opt-in cap only
    protects callers who already suspected the output would be large."""
    assert sgrep.DEFAULT_MAX_TOKENS > 0


@needs_rg
def test_default_budget_caps_a_large_search(tmp_path):
    _wide_tree(tmp_path)
    code, out = run_bytes(["--rg", RG, "-C", "5", "needle", "."], tmp_path)
    assert code == 0
    text = out.decode("utf-8", "replace")
    assert sgrep._tokens_of(text.splitlines()) <= sgrep.DEFAULT_MAX_TOKENS
    # and it names the flag, so the caller knows a bigger cap is available
    assert "--max-tokens" in text


@needs_rg
def test_max_tokens_zero_restores_unbounded_output(tmp_path):
    _wide_tree(tmp_path)
    _, capped = run_bytes(["--rg", RG, "-C", "5", "needle", "."], tmp_path)
    code, full = run_bytes(
        ["--rg", RG, "-C", "5", "--max-tokens", "0", "needle", "."], tmp_path)
    assert code == 0
    assert len(full) > len(capped)


@needs_rg
def test_small_search_is_untouched_by_the_default(tmp_path):
    """The default must be invisible for ordinary calls - a cap that
    reshapes everyday output would just be a different kind of noise."""
    (tmp_path / "one.py").write_text("a\nneedle here\nb\n", encoding="utf-8")
    _, deflt = run_bytes(["--rg", RG, "needle", "."], tmp_path)
    _, unbounded = run_bytes(["--rg", RG, "--max-tokens", "0", "needle", "."],
                             tmp_path)
    assert deflt == unbounded


def test_context_lines_carry_no_path_prefix():
    """Context lines are situating text, not claims, and sit under a header
    that already names the file. Repeating the path on each one was the
    bulk of sgrep's overhead against raw `rg` (savings_record.md: 193 of
    297 credited calls printed more than the dump they replaced)."""
    files = canned("context.jsonl")
    weights, extra = default_conf()
    ranked = sgrep.rank(files, weights, extra)
    out = sgrep.apply_budget(ranked, files, _Args(context=1, max_tokens=0))
    ctx = [l for l in out if re.match(r"^\s*\d+- ", l)]
    assert ctx, "expected context lines"
    for line in ctx:
        assert ".py" not in line.split("- ", 1)[0], line


def test_match_lines_still_carry_path_and_line():
    """The other half of the trade: every line that makes a claim about
    code stays followable with xread (INVARIANTS.md)."""
    files = canned("context.jsonl")
    weights, extra = default_conf()
    ranked = sgrep.rank(files, weights, extra)
    out = sgrep.apply_budget(ranked, files, _Args(context=1, max_tokens=0))
    matches = [l for l in out
               if not l.startswith(("==", "(")) and l.strip()
               and not re.match(r"^\s*\d+- ", l)]
    assert matches, "expected match lines"
    for line in matches:
        assert re.match(r"^\S+:\d+: ", line), line


def test_reduced_context_is_announced():
    """Dropped context must not read as absent context."""
    files = canned("context.jsonl")
    weights, extra = default_conf()
    ranked = sgrep.rank(files, weights, extra)
    full = sgrep.apply_budget(ranked, files, _Args(context=3))
    tight = sgrep.apply_budget(
        ranked, files,
        _Args(context=3, max_tokens=sgrep._tokens_of(full) - 1))
    assert tight[0].startswith("(context reduced 3 -> ")
    assert "--max-tokens" in tight[0]
    # no note when nothing was taken away
    assert not full[0].startswith("(context reduced")


# ------------------------------------------- rg errors and wide searches

import threading  # noqa: E402  (grouped with the tests that need it)
import time  # noqa: E402

MATCH_EVENT = json.dumps({"type": "match", "data": {
    "path": {"text": "a.txt"}, "lines": {"text": "needle here\n"},
    "line_number": 1}})


def _fake_rg(monkeypatch, tmp_path, stderr_bytes, exit_code):
    """Swap the rg binary for a script: floods stderr with `stderr_bytes`
    bytes first, then emits one match on stdout and exits `exit_code`."""
    script = tmp_path / "fake_rg.py"
    script.write_text(
        "import sys\n"
        "line = 'rg: some/dir: Access is denied. (os error 5)\\n'\n"
        "sys.stderr.write(line * (%d // len(line) + 1))\n"
        "sys.stderr.flush()\n"
        "print(%r)\n"
        "sys.exit(%d)\n" % (stderr_bytes, MATCH_EVENT, exit_code),
        encoding="utf-8")
    spawned = []
    real_popen = subprocess.Popen

    def fake_popen(cmd, **kw):
        proc = real_popen([sys.executable, str(script)] + cmd[1:], **kw)
        spawned.append(proc)
        return proc

    monkeypatch.setattr(sgrep.subprocess, "Popen", fake_popen)
    return spawned


def test_stderr_flood_does_not_deadlock(monkeypatch, tmp_path):
    """rg writes a stderr line per unreadable path. Reading stderr only after
    stdout hit EOF let that pipe fill, block rg mid-write, and hang both
    processes forever - far more than one pipe buffer here."""
    spawned = _fake_rg(monkeypatch, tmp_path, 400_000, 2)
    result = {}

    def call():
        result["out"] = sgrep.run_rg("rg", ["--", "needle", "."])

    t = threading.Thread(target=call, daemon=True)
    t.start()
    t.join(timeout=60)
    if t.is_alive():
        for proc in spawned:
            proc.kill()
        pytest.fail("run_rg deadlocked on a full stderr pipe")
    files, errors = result["out"]
    assert files["a.txt"]["count"] == 1
    assert "Access is denied" in errors
    assert "more error lines" in errors      # quoted lines are capped


def test_partial_rg_error_keeps_the_matches(monkeypatch, tmp_path, capsys):
    """rg exits 2 for any error, even with matches in every other path; the
    matches used to be discarded, so one bad path read as no output."""
    _fake_rg(monkeypatch, tmp_path, 10, 2)
    code, out, err = run(["needle", "."], capsys)
    assert code == 2                          # grep: an error is still 2
    assert "a.txt:1: needle here" in out
    assert "rg reported errors" in err and "Access is denied" in err


@needs_rg
def test_cli_bad_path_among_good_ones_keeps_the_matches(capsys):
    code, out, err = run(["--rg", RG, "needle", TREE,
                          os.path.join(TREE, "no-such-dir-zz")], capsys)
    assert code == 2
    assert "auth.py (9 matches)" in out
    assert "no-such-dir-zz" in err


def _synthetic(nfiles):
    """nfiles matching files with varied match counts and path lengths."""
    files = {}
    for i in range(nfiles):
        n = 1 + (i * 7) % 9
        path = "pkg%d/%s/file_%05d.py" % (i % 5, "sub" * (i % 3), i)
        files[path] = {"count": n, "contexts": {},
                       "matches": [(k + 1, "needle %d call(%d)" % (i, k))
                                   for k in range(n)]}
    return files


def _linear_budget(ranked, files, max_tokens):
    """The pre-0.5.0 file-count rung, one file at a time: the reference the
    binary search must agree with (context 0, representatives capped at 1)."""
    for n in range(len(ranked), 0, -1):
        lines = sgrep.render(ranked, files, 0, 1, n, False, False)
        if sgrep._tokens_of(lines) <= max_tokens:
            return lines
    return None


def test_file_count_search_matches_the_linear_scan():
    files = _synthetic(120)
    weights, extra = default_conf()
    ranked = sgrep.rank(files, weights, extra)
    for budget in (60, 150, 400, 900, 1500):
        want = _linear_budget(ranked, files, budget)
        got = sgrep.apply_budget(ranked, files, _Args(max_tokens=budget))
        if want is not None:
            assert got == want, budget


def test_budget_on_a_very_wide_search_is_fast():
    """20,000 matching files used to take nearly 8 minutes to fit the
    default budget; the file-count rung now costs O(log n) renders."""
    files = _synthetic(20_000)
    weights, extra = default_conf()
    ranked = sgrep.rank(files, weights, extra)
    start = time.monotonic()
    lines = sgrep.apply_budget(
        ranked, files, _Args(max_tokens=sgrep.DEFAULT_MAX_TOKENS))
    assert time.monotonic() - start < 15
    assert sgrep._tokens_of(lines) <= sgrep.DEFAULT_MAX_TOKENS
    assert re.match(r"^\(\+\d+ more files with \d+ matches\)$", lines[-1])


def test_files_only_announces_files_cut_by_the_budget():
    """A --files-only list trimmed to fit must not pass as the complete
    list of matching files."""
    files = _synthetic(400)
    weights, extra = default_conf()
    ranked = sgrep.rank(files, weights, extra)
    args = _Args(max_tokens=300)
    args.files_only = True
    lines = sgrep.apply_budget(ranked, files, args)
    assert sgrep._tokens_of(lines) <= 300
    m = re.match(r"^\(\+(\d+) more files with \d+ matches\)$", lines[-1])
    assert m, lines[-1]
    assert len(lines) - 1 + int(m.group(1)) == len(ranked)
    # an uncut list carries no marker
    whole = sgrep.apply_budget(ranked, files, _Args(max_tokens=0))
    assert not whole[-1].startswith("(+")


@needs_rg
def test_dash_n_is_accepted_as_a_no_op(capsys):
    """grep habit: -n used to be an argparse error and a wasted call."""
    code, out, _ = run(["-n"] + rg_args(), capsys)
    code2, out2, _ = run(rg_args(), capsys)
    assert code == code2 == 0 and out == out2


@needs_rg
def test_dash_e_sets_the_pattern_and_positionals_are_paths(capsys):
    """grep habit: -e PATTERN was an argparse error (v0.8.1)."""
    code, out, _ = run(["--rg", RG, "-e", "needle", TREE], capsys)
    code2, out2, _ = run(rg_args(), capsys)
    assert code == code2 == 0 and out == out2


@needs_rg
def test_dash_e_finds_a_leading_dash_pattern(tmp_path, capsys):
    (tmp_path / "a.txt").write_text("x -foo y\n", encoding="utf-8")
    code, out, _ = run(["--rg", RG, "-e", "-foo", str(tmp_path)], capsys)
    assert code == 0 and "-foo" in out


def test_leading_dash_pattern_error_names_the_fix(capsys):
    with pytest.raises(SystemExit) as exc:
        sgrep.main(["-foo", "."])
    assert exc.value.code == 2
    assert "-e PATTERN or -- PATTERN" in capsys.readouterr().err


def test_missing_pattern_is_a_usage_error(capsys):
    with pytest.raises(SystemExit) as exc:
        sgrep.main([])
    assert exc.value.code == 2
    assert "PATTERN is required" in capsys.readouterr().err


@pytest.mark.parametrize("n", ["-1", "-5"])
def test_negative_max_tokens_is_refused(n, capsys):
    """-5 used to print a one-row stub with exit 0 (v0.8.1)."""
    with pytest.raises(SystemExit) as exc:
        sgrep.main(["needle", ".", "--max-tokens", n])
    assert exc.value.code == 2
    assert "must be >= 0" in capsys.readouterr().err


# ------------------------------------------------ v0.7.0 review fixes

@pytest.mark.parametrize("toml,msg", [
    ('[weights]\nsrc = "high"\n', "weights.src must be a number"),
    ("[weights]\nsrc = true\n", "weights.src must be a number"),
    ('[classes]\ngenerated = "dist/*"\n', "classes.generated must be a list"),
    ("[classes]\ntests = [1]\n", "classes.tests must be a list"),
])
def test_config_value_types_are_checked(tmp_path, toml, msg):
    cfg = tmp_path / "s.toml"
    cfg.write_text(toml, encoding="utf-8")
    with pytest.raises(sgrep.SgrepError) as exc:
        sgrep.load_config(str(cfg))
    assert msg in str(exc.value)


def _tally_log(tmp_path, n=13):
    p = tmp_path / "dev.log"
    p.write_text("".join(" PATCH /api/v1/sermons/%d %d in 5ms\n"
                         % (i, 500 if i % 4 == 0 else 200)
                         for i in range(n)), encoding="utf-8")
    return str(p)


@needs_rg
def test_plain_prints_every_row_without_headers(tmp_path, capsys):
    """Collapsed output piped to `sort | uniq -c` read 7 for 13 lines."""
    log = _tally_log(tmp_path)
    code, out, _ = run(["--rg", RG, "--plain", "PATCH", log], capsys)
    rows = out.splitlines()
    assert code == 0 and len(rows) == 13
    assert all(re.match(r"^.+:\d+: PATCH ", r) for r in rows), rows[:2]
    assert not any(r.startswith("==") or "more similar" in r for r in rows)


@needs_rg
def test_plain_refuses_rather_than_drops_rows(tmp_path, capsys):
    log = _tally_log(tmp_path)
    code, out, err = run(["--rg", RG, "--plain", "--max-tokens", "20",
                          "PATCH", log], capsys)
    assert code == 2 and out == ""
    assert "never drops rows" in err


@needs_rg
def test_plain_keeps_rows_past_the_per_file_store_cap(tmp_path, capsys):
    n = sgrep.MAX_STORED + 5
    log = _tally_log(tmp_path, n)
    code, out, _ = run(["--rg", RG, "--plain", "--max-tokens", "0",
                        "PATCH", log], capsys)
    assert code == 0 and len(out.splitlines()) == n


def test_plain_rejects_list_modes(capsys):
    with pytest.raises(SystemExit) as exc:
        sgrep.main(["--plain", "--files-only", "x"])
    assert exc.value.code == 2


@needs_rg
def test_output_lines_end_in_lf_on_every_platform():
    """Text-mode stdout wrote \r\n on Windows; `$(sgrep --files-only)`
    then kept a \r on every path but the last."""
    proc = subprocess.run([sys.executable, SGREP, "--rg", RG, "--files-only",
                           "needle", TREE], capture_output=True)
    assert proc.returncode == 0
    assert b"\r" not in proc.stdout and proc.stdout.count(b"\n") >= 2


@pytest.mark.parametrize("kind", ["dir", "file"])
def test_unrunnable_rg_is_clean_exit_2(tmp_path, capsys, kind):
    """A directory or non-executable file as --rg tracebacked with exit 1,
    which callers read as "no matches"."""
    if kind == "dir":
        bad = tmp_path
    else:
        bad = tmp_path / "a.py"
        bad.write_text("alpha\n")
    code, out, err = run(["--rg", str(bad), "alpha", str(tmp_path)], capsys)
    assert code == 2 and out == ""
    assert err.startswith("sgrep: cannot run ripgrep (")
    assert "Traceback" not in err and len(err.strip().splitlines()) == 1


def test_non_utf8_line_decodes_with_replacement():
    """rg sends {"bytes": base64} for a non-UTF-8 line; reading only "text"
    printed the match as an empty `path:1: ` row."""
    import base64
    raw = b"caf" + bytes([0xE9]) + b" alpha" + bytes([10])
    event = {"type": "match", "data": {
        "path": {"text": "latin1.txt"}, "line_number": 1,
        "lines": {"bytes": base64.b64encode(raw).decode()}}}
    files = sgrep.parse_stream([json.dumps(event)])
    assert files["latin1.txt"]["matches"] == [(1, "caf" + chr(0xFFFD) +
                                               " alpha")]


@needs_rg
def test_non_utf8_match_line_shows_text(tmp_path, capsys):
    f = tmp_path / "latin1.txt"
    f.write_bytes(b"caf" + bytes([0xE9]) + b" alpha" + bytes([10]))
    code, out, _ = run(["--rg", RG, "alpha", str(f)], capsys)
    assert code == 0
    assert out.splitlines()[1].endswith(": caf" + chr(0xFFFD) + " alpha")


def _events(path, items):
    """rg --json lines for [(kind, line, text)]."""
    return [json.dumps({"type": kind, "data": {
        "path": {"text": path}, "line_number": line,
        "lines": {"text": text + chr(10)}}}) for kind, line, text in items]


def test_counts_only_announces_files_cut_by_budget(capsys):
    """--counts-only kept 7 of 300 rows under --max-tokens 40 with no
    marker; the total line read as a summary of the rows above it."""
    files = {"wide/f%d.txt" % i: {"count": 1, "matches": [(1, "needle")],
                                  "contexts": {}} for i in range(1, 301)}
    ranked = sorted(files)
    lines = sgrep.render(ranked, files, 0, None, 7, True, False)
    assert lines[-2] == "(+293 more files with 293 matches)"
    assert lines[-1] == "total: 300 matches in 300 files"


@needs_rg
def test_counts_only_budget_drop_is_marked_e2e(tmp_path, capsys):
    wide = tmp_path / "wide"
    wide.mkdir()
    for i in range(1, 301):
        (wide / ("f%d.txt" % i)).write_text("needle %d" % i)
    code, out, _ = run(["--rg", RG, "needle", str(wide), "--counts-only",
                        "--max-tokens", "60"], capsys)
    assert code == 0
    rows = out.splitlines()
    shown = sum(1 for r in rows if r.lstrip().startswith("1  "))
    assert shown < 300
    assert ("(+%d more files with %d matches)" % (300 - shown, 300 - shown)
            in rows) or any("elided for --max-tokens" in r for r in rows)
    assert sgrep._tokens_of(rows) <= 60


def test_store_cap_keeps_distinct_line_after_cap():
    """A distinct line after 250 near-duplicates was never stored, so the
    digest called it "similar" (the archived collapse bug, past 200)."""
    items = [("match", i + 1, "alpha = %d" % i) for i in range(250)]
    items.append(("match", 251, "alpha DISTINCT_UNIQUE_LINE"))
    files = sgrep.parse_stream(_events("many.py", items))
    lines = sgrep.render(["many.py"], files, 0, None, 1, False, False)
    assert "many.py:251: alpha DISTINCT_UNIQUE_LINE" in lines
    assert lines[-1] == "(+249 more similar)"


def test_store_cap_announces_unexamined_matches():
    """Past both caps, unseen lines can't be called "similar"."""
    items = [("match", i + 1, "beta_" + "x" * (i + 1)) for i in range(450)]
    files = sgrep.parse_stream(_events("d.py", items))
    assert files["d.py"]["unexamined"] == 50
    lines = sgrep.render(["d.py"], files, 0, None, 1, False, False)
    assert lines[-1].startswith("(+50 more not examined: past the per-file "
                                "store cap")
    assert not any("similar" in l for l in lines)


def test_store_cap_keeps_context_for_every_stored_match():
    """Context was capped at 400 lines per file, so -C 3 lost the context
    of every match past the ~66th."""
    items = []
    n = 0
    for i in range(150):
        for k, t in enumerate(["pad a", "pad b", "pad c", "hit = %d" % i,
                               "pad d", "pad e", "pad f"]):
            n += 1
            items.append(("match" if k == 3 else "context", n, t))
    for k, t in enumerate(["pad before", "hit UNIQUE", "pad after"]):
        n += 1
        items.append(("match" if k == 1 else "context", n, t))
    files = sgrep.parse_stream(_events("ctx.py", items))
    lines = sgrep.render(["ctx.py"], files, 3, None, 1, False, False)
    i = lines.index("ctx.py:1052: hit UNIQUE")
    assert lines[i - 1].endswith("- pad before")
    assert lines[i + 1].endswith("- pad after")


@needs_rg
def test_no_collapse_unbounded_lists_every_match(tmp_path, capsys):
    """--no-collapse --max-tokens 0 stopped at 200 rows + "(+51 more)"."""
    f = tmp_path / "many.py"
    f.write_text("".join("alpha = %d%s" % (i, chr(10)) for i in range(250))
                 + "alpha DISTINCT_UNIQUE_LINE" + chr(10))
    code, out, _ = run(["--rg", RG, "alpha", str(f), "--no-collapse",
                        "--max-tokens", "0"], capsys)
    rows = out.splitlines()
    assert code == 0 and len(rows) == 252
    assert rows[-1].endswith(":251: alpha DISTINCT_UNIQUE_LINE")


@needs_rg
@pytest.mark.parametrize("flag", ["-c", "--count"])
def test_grep_count_flag_means_counts_only(capsys, flag):
    """grep's -c was an argparse error that cost a round trip."""
    want = run(rg_args("--counts-only"), capsys)
    assert want[0] == 0 and want[1]
    assert run(rg_args(flag), capsys) == want
