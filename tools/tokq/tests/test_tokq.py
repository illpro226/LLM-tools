import io
import os
import subprocess
import sys
import time

import pytest

import tokq

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def fx(name):
    return os.path.join(FIX, name)


def run(argv, capsys):
    code = tokq.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def heuristic_tokens(nbytes):
    return round(nbytes / tokq.BYTES_PER_TOKEN)


# ---------------------------------------------------------------- estimator

def test_heuristic_estimate_and_header(capsys):
    code, out, _ = run(["--tokenizer", "heuristic", fx("plain_100b.txt")], capsys)
    assert code == 0
    assert "# estimator: heuristic (bytes/3.7)" in out
    assert "%d  %s" % (heuristic_tokens(100), fx("plain_100b.txt")) in out


def test_fallback_engages_when_tiktoken_unavailable(capsys, monkeypatch):
    # Block the import even if tiktoken is installed on this machine.
    monkeypatch.setitem(sys.modules, "tiktoken", None)
    code, out, _ = run(["--tokenizer", "auto", fx("plain_100b.txt")], capsys)
    assert code == 0
    assert "heuristic" in out.splitlines()[0]


def test_tiktoken_real_counts(capsys):
    tiktoken = pytest.importorskip("tiktoken")
    enc = tiktoken.get_encoding("o200k_base")
    with open(fx("plain_100b.txt")) as fh:
        expected = len(enc.encode(fh.read()))
    code, out, _ = run(["--tokenizer", "tiktoken", fx("plain_100b.txt")], capsys)
    assert code == 0
    assert "tiktoken (o200k_base)" in out.splitlines()[0]
    assert "%d  %s" % (expected, fx("plain_100b.txt")) in out


def test_estimator_stated_exactly_once(capsys):
    _, out, _ = run(["--tokenizer", "heuristic",
                     fx("plain_100b.txt"), fx("bundle.js")], capsys)
    headers = [l for l in out.splitlines() if l.startswith("# estimator:")]
    assert len(headers) == 1


# -------------------------------------------------------------------- meter

def test_meter_total_sums_files(capsys):
    _, out, _ = run(["--tokenizer", "heuristic",
                     fx("plain_100b.txt"), fx("bundle.js")], capsys)
    total = heuristic_tokens(100) + heuristic_tokens(1201)
    assert "%d  total (2 files)" % total in out


def test_meter_stdin(capsys, monkeypatch):
    class FakeStdin:
        buffer = io.BytesIO(b"x" * 37)

    monkeypatch.setattr(sys, "stdin", FakeStdin)
    code, out, _ = run(["--tokenizer", "heuristic", "-"], capsys)
    assert code == 0
    assert "%d  (stdin)" % heuristic_tokens(37) in out


def test_meter_flags_binary(capsys):
    _, out, _ = run(["--tokenizer", "heuristic", fx("binaryish.dat")], capsys)
    assert "[binary: size-based estimate]" in out


def test_binary_check_by_byte_value_and_ratio(tmp_path, capsys):
    """Pins the rule across the v0.2.2 rewrite: NUL, or over 30% controls."""
    for b in range(256):
        (tmp_path / ("byte%03d" % b)).write_bytes(bytes([b]) * 10)
    (tmp_path / "ratio30").write_bytes(b"\x01" * 30 + b"a" * 70)
    (tmp_path / "ratio31").write_bytes(b"\x01" * 31 + b"a" * 69)
    _, out, _ = run(["--tokenizer", "heuristic", "--max-tokens", "0"]
                    + sorted(str(p) for p in tmp_path.iterdir()), capsys)
    binary = {os.path.basename(l.split("  ")[-2]) for l in out.splitlines()
              if l.endswith("[binary: size-based estimate]")}
    controls = [b for b in range(32) if b not in (9, 10, 13)] + [127]
    assert binary == {"byte%03d" % b for b in controls} | {"ratio31"}


def test_meter_missing_file_exits_nonzero(capsys):
    code, out, err = run(["--tokenizer", "heuristic", fx("nope.txt")], capsys)
    assert code == 2
    assert "nope.txt" in err


# ---------------------------------------------------------------------- dir

def test_dir_heaviest_first_with_percentages(capsys):
    _, out, _ = run(["dir", fx("tree"), "--tokenizer", "heuristic"], capsys)
    # 400 + 200 + 100 bytes -> 108 + 54 + 27 tokens, total 189
    assert ": 189 tokens across 3 files" in out
    lines = out.splitlines()
    order = [l.split()[-1] for l in lines if "%" in l]
    assert order == ["a.txt", "sub/", "sub/b.txt", "sub/c.txt"]
    assert " 57.1%  a.txt" in out
    assert " 42.9%  sub/" in out
    assert " 14.3%  sub/c.txt" in out


def test_dir_prunes_skip_list(capsys):
    _, out, _ = run(["dir", fx("tree"), "--tokenizer", "heuristic"], capsys)
    assert "node_modules" not in out


def test_dir_deterministic(capsys):
    _, first, _ = run(["dir", fx("tree"), "--tokenizer", "heuristic"], capsys)
    _, second, _ = run(["dir", fx("tree"), "--tokenizer", "heuristic"], capsys)
    assert first == second


def test_dir_top_truncates(capsys):
    _, out, _ = run(["dir", fx("tree"), "--top", "2",
                     "--tokenizer", "heuristic"], capsys)
    assert "(+2 more paths" in out


# --------------------------------------------------------------------- lint

def lint(paths, capsys, *extra):
    return run(["lint", "--tokenizer", "heuristic", *extra, *paths], capsys)


def test_lint_lockfile_by_name(capsys):
    _, out, _ = lint([fx("package-lock.json")], capsys)
    assert "LOCKFILE" in out
    assert "structo" in out


def test_lint_minified_by_name(capsys):
    _, out, _ = lint([fx("tiny.min.js")], capsys)
    assert "MINIFIED" in out


def test_lint_minified_by_long_lines(capsys):
    _, out, _ = lint([fx("bundle.js")], capsys)
    assert "MINIFIED" in out
    assert "max line 1200 bytes" in out


def test_lint_max_line_past_the_sample_says_so(tmp_path, capsys):
    """A 10 MB line was reported as `max line 65536 chars` (v0.2.1)."""
    big = tmp_path / "big.txt"
    big.write_text("word " * 40000, encoding="utf-8")
    _, out, _ = lint([str(big)], capsys)
    assert "max line >=65536 bytes; first 64 KB sampled" in out


def test_lint_high_entropy(capsys):
    _, out, _ = lint([fx("entropy.b64")], capsys)
    assert "HIGH-ENTROPY" in out


def test_lint_binary(capsys):
    _, out, _ = lint([fx("binaryish.dat")], capsys)
    assert "BINARY" in out


def test_lint_big_source_suggests_xread(capsys, tmp_path):
    big = tmp_path / "big.py"
    big.write_text("def f():\n    return 1\n" * 900)  # ~20 KB, short lines
    _, out, _ = lint([str(big)], capsys, "--threshold", "1000")
    assert "BIG-FILE" in out
    assert "xread" in out


def test_lint_big_data_suggests_structo(capsys, tmp_path):
    big = tmp_path / "big.json"
    rows = ",\n".join('{"id": %d, "name": "row"}' % i for i in range(700))
    big.write_text("[\n%s\n]\n" % rows)
    _, out, _ = lint([str(big)], capsys, "--threshold", "1000")
    assert "BIG-DATA" in out
    assert "structo" in out


def test_lint_big_dir_suggests_repomap(capsys, tmp_path):
    d = tmp_path / "src"
    d.mkdir()
    for i in range(4):
        (d / ("mod%d.py" % i)).write_text("x = 1\n" * 300)
    _, out, _ = lint([str(d)], capsys, "--threshold", "1000")
    assert "BIG-DIR" in out
    assert "repomap" in out


def test_lint_clean_file_no_findings(capsys):
    code, out, _ = lint([fx("plain_100b.txt")], capsys)
    assert code == 0
    assert "0 findings" in out


# ------------------------------------------------------------- budget gate

def test_budget_boundary_not_exceeded(capsys):
    # plain_100b.txt is exactly 27 heuristic tokens; at the boundary it passes.
    code, out, _ = lint([fx("plain_100b.txt")], capsys, "--budget", "27")
    assert code == 0
    assert "BUDGET EXCEEDED" not in out


def test_budget_exceeded_exits_nonzero(capsys):
    code, out, _ = lint([fx("plain_100b.txt")], capsys, "--budget", "26")
    assert code == 1
    assert "BUDGET EXCEEDED" in out


def test_budget_zero_fails_a_non_empty_path(capsys):
    """`--budget 0` used to double as "off" and passed anything (v0.2.1)."""
    code, out, _ = lint([fx("plain_100b.txt")], capsys, "--budget", "0")
    assert code == 1
    assert "BUDGET EXCEEDED" in out


def test_no_budget_is_no_gate(capsys):
    code, out, _ = lint([fx("plain_100b.txt")], capsys)
    assert code == 0 and "BUDGET EXCEEDED" not in out


@pytest.mark.parametrize("argv", [
    ["dir", ".", "--top", "0"], ["dir", ".", "--top", "-1"],
    ["lint", ".", "--budget", "-1"], ["lint", ".", "--max-tokens", "-5"],
    ["x.txt", "--max-tokens", "-1"]])
def test_out_of_range_ints_are_refused(argv, capsys):
    with pytest.raises(SystemExit) as exc:
        tokq.main(argv)
    assert exc.value.code == 2
    assert "must be >= " in capsys.readouterr().err


# ------------------------------------------------------------------ startup

def test_fallback_startup_under_100ms():
    # Spec: <100 ms in the fallback path. Allow a 5x multiplier for slow/cold
    # CI machines; take the best of three runs to shed interpreter cold-start
    # noise from the measurement.
    script = os.path.join(os.path.dirname(FIX), "..", "tokq.py")
    cmd = [sys.executable, script, "--tokenizer", "heuristic",
           fx("plain_100b.txt")]
    best = min(_timed_run(cmd) for _ in range(3))
    assert best < 0.5, "fallback startup took %.3fs" % best


def _timed_run(cmd):
    start = time.perf_counter()
    subprocess.run(cmd, check=True, capture_output=True)
    return time.perf_counter() - start


# ------------------------------------------------ stderr encoding (INVARIANTS)

def test_pin_utf8_covers_stderr():
    """Error text carries the same non-ASCII punctuation as normal output
    and is read by the same agent; a cp1252 console would emit invalid
    UTF-8 bytes. stdout was pinned long before stderr was."""
    import io as _io
    import sys as _sys
    saved = _sys.stdout, _sys.stderr
    try:
        _sys.stdout = _io.TextIOWrapper(_io.BytesIO(), encoding="cp1252")
        _sys.stderr = _io.TextIOWrapper(_io.BytesIO(), encoding="cp1252")
        tokq._pin_utf8()
        assert _sys.stdout.encoding.lower().replace("-", "") == "utf8"
        assert _sys.stderr.encoding.lower().replace("-", "") == "utf8"
    finally:
        _sys.stdout, _sys.stderr = saved


# ------------------------------------------------ v0.1.2 review fixes

def _many_files(tmp_path, n=30, size=4000):
    for i in range(n):
        (tmp_path / ("f%02d.txt" % i)).write_text("x" * size, encoding="utf-8")
    return sorted(str(p) for p in tmp_path.iterdir())


def test_capped_meter_keeps_the_total(tmp_path, capsys):
    """The cap cut from the end, and the total was the last line."""
    paths = _many_files(tmp_path)
    code, out, _ = run(["--tokenizer", "heuristic", "--max-tokens", "40"]
                       + paths, capsys)
    lines = out.splitlines()
    assert code == 0
    assert lines[-1].endswith("total (30 files)")
    assert any("elided for --max-tokens 40" in l for l in lines)


def test_capped_lint_keeps_summary_and_budget_verdict(tmp_path, capsys):
    """A capped `lint --budget` exited 1 with the BUDGET EXCEEDED line cut."""
    _many_files(tmp_path, size=20000)
    code, out, _ = run(["lint", str(tmp_path), "--tokenizer", "heuristic",
                        "--budget", "100", "--max-tokens", "40"], capsys)
    lines = out.splitlines()
    assert code == 1
    assert lines[-1].startswith("BUDGET EXCEEDED: ")
    assert lines[-2].endswith("tokens") and "finding" in lines[-2]


def test_capped_dir_keeps_the_more_paths_line(tmp_path, capsys):
    _many_files(tmp_path)
    code, out, _ = run(["dir", str(tmp_path), "--top", "25",
                        "--max-tokens", "30"], capsys)
    assert out.splitlines()[-1] == "(+5 more paths; use --top N)"


def test_lint_reports_the_rest_after_a_missing_path(tmp_path, capsys):
    """A missing path returned 2 at once, discarding findings already made."""
    big = tmp_path / "big.py"
    big.write_text("x = 1\n" * 5000, encoding="utf-8")
    code, out, err = run(["lint", str(tmp_path / "nope.txt"), str(big),
                          "--tokenizer", "heuristic"], capsys)
    assert code == 2
    assert "nope.txt" in err
    assert "BIG-FILE" in out and "1 finding" in out


def test_walk_skips_a_file_that_cannot_be_statted(tmp_path, monkeypatch):
    (tmp_path / "ok.txt").write_text("a", encoding="utf-8")
    (tmp_path / "gone.txt").write_text("b", encoding="utf-8")
    real = os.path.getsize

    def flaky(path):
        if path.endswith("gone.txt"):
            raise PermissionError(13, "Permission denied")
        return real(path)

    monkeypatch.setattr(tokq.os.path, "getsize", flaky)
    assert [rel for rel, _ in tokq._walk(str(tmp_path))] == ["ok.txt"]


def test_default_budget_is_on(tmp_path, capsys):
    """docs/decisions/0011: metering 2000 files printed every row."""
    paths = _many_files(tmp_path, n=2000, size=10)
    code, out, _ = run(["--tokenizer", "heuristic"] + paths, capsys)
    assert code == 0
    assert len(out) // 4 <= 2000 + 50
    assert "elided for --max-tokens 2000" in out
    assert out.splitlines()[-1].endswith("total (2000 files)")


def test_small_input_identical_with_and_without_default(tmp_path, capsys):
    paths = _many_files(tmp_path, n=3, size=10)
    _, default, _ = run(["--tokenizer", "heuristic"] + paths, capsys)
    _, unbounded, _ = run(["--tokenizer", "heuristic", "--max-tokens", "0"]
                          + paths, capsys)
    assert default == unbounded
