import os
import re
import sys

import pytest

import runlite

FIX = os.path.join(os.path.dirname(__file__), "fixtures", "logs")


def log(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as fh:
        return fh.read()


def extractor(name):
    if name == "generic":
        return runlite.GENERIC
    return next(e for e in runlite.EXTRACTORS if e.name == name)


def parse(name, fixture):
    return extractor(name).parse(log(fixture))


def run(argv, capsys):
    code = runlite.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


# -------------------------------------------------------------------- runner

def test_exit_code_passthrough_failure(capsys):
    code, out, _ = run(["--", sys.executable, "-c", "raise SystemExit(3)"],
                       capsys)
    assert code == 3
    assert out.startswith("# runlite: exit 3 in ")


def test_exit_code_passthrough_success(capsys):
    code, out, _ = run(["--", sys.executable, "-c", "print('ok')"], capsys)
    assert code == 0
    assert re.search(r"exit 0 in \d+\.\d\ds", out)


def test_stdout_stderr_merged(tmp_path, capsys):
    dest = tmp_path / "log.txt"
    prog = ("import sys; sys.stdout.write('to-out\\n'); "
            "sys.stderr.write('to-err\\n')")
    code, _, _ = run(["--full-log", str(dest), "--",
                      sys.executable, "-c", prog], capsys)
    assert code == 0
    text = dest.read_text()
    assert "to-out" in text and "to-err" in text


def test_command_not_found(capsys):
    code, _, err = run(["--", "runlite-no-such-cmd-xyz"], capsys)
    assert code == 127
    assert "command not found" in err


def test_no_command_given(capsys):
    code, _, err = run([], capsys)
    assert code == 125
    assert "no command" in err


def test_resolve_windows_cmd(monkeypatch):
    # PATHEXT shims (npx.cmd) resolve through shutil.which; unknown names
    # pass through untouched so the 127 path reports the bare name.
    shim = r"C:\npm\npx.cmd"
    monkeypatch.setattr(runlite.shutil, "which",
                        lambda name: shim if name == "npx" else None)
    assert runlite._resolve_windows_cmd(["npx", "tsc", "--noEmit"]) == \
        [shim, "tsc", "--noEmit"]
    assert runlite._resolve_windows_cmd(["nosuch", "-x"]) == ["nosuch", "-x"]


def test_resolve_shell_script_uses_git_bash(tmp_path, monkeypatch):
    # known-issue runlite-cannot-run-sh-scripts-on-windows: a .sh file or a
    # `#!` sh/bash script goes through Git Bash; other files are untouched.
    bash = r"C:\Git\bin\bash.exe"
    monkeypatch.setattr(runlite, "_git_bash", lambda: bash)
    monkeypatch.setattr(runlite.shutil, "which", lambda name: None)
    sh = tmp_path / "deploy.sh"
    sh.write_text("echo hi\n")
    shebang = tmp_path / "build"
    shebang.write_text("#!/usr/bin/env bash\necho hi\n")
    other = tmp_path / "tool"
    other.write_text("#!/usr/bin/env python\n")
    assert runlite._resolve_windows_cmd([str(sh), "a"]) == [bash, str(sh), "a"]
    assert runlite._resolve_windows_cmd([str(shebang)]) == [bash, str(shebang)]
    assert runlite._resolve_windows_cmd([str(other)]) == [str(other)]


def test_windows_cmd_shim_runs(tmp_path, capsys, monkeypatch):
    # End-to-end repro of known-issue runlite-npx-not-found-windows: a bare
    # name that only exists as a .cmd shim on PATH must spawn, not 127.
    if os.name != "nt":
        import pytest
        pytest.skip("windows-only: .cmd shims")
    (tmp_path / "shimtool.cmd").write_text("@echo off\necho shim-ran\n")
    monkeypatch.setenv("PATH",
                       str(tmp_path) + os.pathsep + os.environ.get("PATH", ""))
    code, out, _ = run(["--", "shimtool"], capsys)
    assert code == 0
    assert "exit 0" in out


def test_split_argv_without_separator():
    assert runlite._split_argv(["--max-tokens", "50", "echo", "hi"]) == (
        ["--max-tokens", "50"], ["echo", "hi"])
    assert runlite._split_argv(["--", "--max-tokens", "5"]) == (
        [], ["--max-tokens", "5"])


# ----------------------------------------------------------------- detection

def test_detect_by_command_name():
    assert runlite.detect(["pytest", "-x"], "").name == "pytest"
    assert runlite.detect(["python", "-m", "pytest"], "").name == "pytest"
    assert runlite.detect(["go", "test", "./..."], "").name == "go test"
    assert runlite.detect(["npx", "vitest", "run"], "").name == "jest/vitest"
    assert runlite.detect(["clang", "-c", "x.c"], "").name == "cc"


def test_detect_by_fingerprint_when_wrapped():
    assert runlite.detect(["make", "test"],
                          log("pytest_fail.log")).name == "pytest"
    assert runlite.detect(["make"], log("cargo_fail.log")).name == "cargo"
    assert runlite.detect(["make"], log("gotest_fail.log")).name == "go test"


def test_detect_generic_fallback():
    assert runlite.detect(["make"], log("mixed_unknown.log")).name == "generic"


def test_next_build_wins_over_jest_bullet_fingerprint():
    """`next build`'s route legend uses ● — jest's failure marker."""
    assert runlite.detect(["npm", "run", "build"],
                          log("next_build_pass.log")).name == "next build"
    assert runlite.detect(["npx", "next", "build"], "").name == "next build"


# ---------------------------------------------------------------- extractors

def test_pytest_failures():
    problems, tail = parse("pytest", "pytest_fail.log")
    assert tail == []
    assert [p["title"] for p in problems] == [
        "FAIL test_login_mfa", "FAIL test_retry_count"]
    assert problems[0]["ref"] == "tests/test_auth.py:24"
    assert problems[1]["ref"] == "tests/test_http.py:41"
    assert any("AssertionError" in d for d in problems[0]["detail"])


def test_pytest_passing_is_green():
    problems, _ = parse("pytest", "pytest_pass.log")
    assert problems == []
    lines = runlite.render(0, 0.31, "pytest", [], [], 0, "")
    assert lines == ["# runlite: exit 0 in 0.31s (pytest) no problems"]


@pytest.mark.parametrize("name,fixture,want", [
    ("pytest", "pytest_pass.log", "12 passed"),
    ("pytest", "pytest_fail.log", "2 failed, 10 passed"),
    ("go test", "gotest_pass.log", "2 packages ok"),
    ("cargo", "cargo_test_fail.log", "7 passed; 1 failed; 0 ignored"),
    ("jest/vitest", "jest_fail.log", "1 failed, 5 passed, 6 total"),
    ("jest/vitest", "vitest_fail.log", "1 failed | 13 passed (14)"),
    ("generic", "mixed_unknown.log", ""),
])
def test_runner_tally(name, fixture, want):
    assert runlite.runner_tally(name, log(fixture)) == want


def test_passing_run_keeps_the_test_count_in_the_header():
    """A pass printed only `no problems`; the count needed a re-run (v0.7.6)."""
    tally = runlite.runner_tally("pytest", log("pytest_pass.log"))
    lines = runlite.render(0, 0.31, "pytest", [], [], 0, "", 655,
                           tally=tally)
    assert lines == ["# runlite: exit 0 in 0.31s (pytest) no problems"
                     " — 12 passed [log 655 B]"]


def test_quiet_pytest_tally_end_to_end(capsys):
    code, out, _ = run(["--", sys.executable, "-c",
                        "print('96 passed, 1 warning in 1.23s')",
                        "pytest"], capsys)
    assert code == 0
    assert "(pytest) no problems — 96 passed, 1 warning [log" in out


@pytest.mark.parametrize("argv", [["--max-tokens", "-1", "--", "x"],
                                  ["trace", "--max-tokens", "-5", "f.log"]])
def test_negative_max_tokens_is_refused(argv, capsys):
    """-5 ran as a tiny budget; usage errors exit 125 (ADR-003)."""
    with pytest.raises(SystemExit) as exc:
        runlite.main(argv)
    assert exc.value.code == 125
    assert "must be >= 0" in capsys.readouterr().err


def test_gotest_failures():
    problems, _ = parse("go test", "gotest_fail.log")
    assert [p["title"] for p in problems] == [
        "FAIL TestLoginMFA", "FAIL TestRetryCount"]
    assert problems[0]["ref"] == "auth_test.go:24"
    assert problems[1]["ref"] == "client_test.go:41"
    assert any("retries = 3, want 5" in d for d in problems[1]["detail"])


def test_gotest_passing_is_green():
    problems, _ = parse("go test", "gotest_pass.log")
    assert problems == []


def test_cargo_compile_error():
    problems, _ = parse("cargo", "cargo_fail.log")
    assert len(problems) == 1
    assert problems[0]["title"] == "error[E0308]: mismatched types"
    assert problems[0]["ref"] == "src/client.rs:17"
    assert not any("aborting due to" in p["title"] for p in problems)


def test_cargo_test_panic():
    problems, _ = parse("cargo", "cargo_test_fail.log")
    assert len(problems) == 1
    assert problems[0]["title"] == "FAIL tests::retry_count"
    assert problems[0]["ref"] == "src/client.rs:41"
    assert any("panicked at" in d for d in problems[0]["detail"])


def test_tsc_errors():
    problems, _ = parse("tsc", "tsc_fail.log")
    assert len(problems) == 2
    assert problems[0]["title"].startswith("error TS2322: ")
    assert problems[0]["ref"] == "src/auth/login.ts:24"
    assert problems[1]["ref"] == "src/http/client.ts:41"


def test_eslint_problems():
    problems, _ = parse("eslint", "eslint_fail.log")
    assert len(problems) == 3
    assert problems[0]["title"] == "error: 'mfa' is not defined (no-undef)"
    assert problems[0]["ref"] == "/repo/src/auth/login.js:24"
    assert problems[1]["title"].startswith("warning: ")
    assert problems[2]["ref"] == "/repo/src/http/client.js:41"


def test_cc_diagnostics():
    problems, _ = parse("cc", "gcc_fail.log")
    assert len(problems) == 2
    assert problems[0]["title"] == "error: expected ';' after expression"
    assert problems[0]["ref"] == "src/client.c:41"
    assert problems[0]["detail"] == [
        "    retries = 3", "              ^", "              ;"]
    assert problems[1]["title"].startswith("warning: unused variable")
    assert problems[1]["ref"] == "src/auth.c:24"
    assert all("generated" not in d for d in problems[1]["detail"])


def test_jest_failure_block():
    problems, _ = parse("jest/vitest", "jest_fail.log")
    assert len(problems) == 1
    assert problems[0]["title"] == "FAIL login › rejects missing MFA"
    assert problems[0]["ref"] == "src/auth/login.test.ts:23"
    assert any("expect(received).toBe(false)" in d
               for d in problems[0]["detail"])


def test_vitest_failure_block():
    problems, _ = parse("jest/vitest", "vitest_fail.log")
    assert len(problems) == 1
    assert problems[0]["title"] == (
        "FAIL src/math.test.ts > add > handles negatives")
    assert problems[0]["ref"] == "src/math.test.ts:14"


def test_generic_keeps_errorish_and_tail():
    problems, tail = parse("generic", "mixed_unknown.log")
    assert len(tail) == 20
    assert tail[0] == "copying artifact core.pkg"
    titles = [p["title"] for p in problems]
    assert "warning: config value 'threads' ignored" in titles
    error = next(p for p in problems if p["title"].startswith("ERROR:"))
    assert error["ref"] == "core/link.c:88"
    # non-errorish early lines appear nowhere in the rendered report
    lines = runlite.render(1, 1.0, "generic", problems, tail, 0, "")
    assert "Step 2/8" not in "\n".join(lines)


def test_next_build_pass_reports_nothing():
    """A green build must not report the route legend as a failure."""
    problems, tail = parse("next build", "next_build_pass.log")
    assert (problems, tail) == ([], [])
    lines = runlite.render(0, 26.13, "next build", problems, tail, 0, "")
    assert lines == ["# runlite: exit 0 in 26.13s (next build) no problems"]


def test_next_build_failure_keeps_the_type_error():
    problems, tail = parse("next build", "next_build_fail.log")
    titles = [p["title"] for p in problems]
    assert "Failed to compile." in titles
    err = next(p for p in problems if p["title"].startswith("Type error:"))
    assert err["ref"].endswith("src/lib/related.ts:42")
    assert tail  # a failing build still carries its trailing lines


# ----------------------------------------------------------------- rendering

def test_exit_zero_drops_failure_shaped_findings():
    """The exit code is the reliable signal; a FAIL under `exit 0` is a
    misfire, and reads to a user as 'the build is failing'."""
    problems = [runlite._problem("FAIL (SSG)", "", ["detail"]),
                runlite._problem("warning: unused import", "src/a.ts:3")]
    lines = runlite.render(0, 26.13, "jest/vitest", problems, [], 0, "")
    assert "FAIL" not in "\n".join(lines)
    assert "warning: unused import  src/a.ts:3" in lines
    assert "1 problem" in lines[0]
    assert lines[1].startswith("# note: dropped 1 failure-shaped finding")


def test_failing_exit_never_reads_as_pass():
    lines = runlite.render(1, 0.02, "pytest", [], [], 0, "")
    assert lines == ["# runlite: exit 1 in 0.02s (pytest) no findings"]
    lines = runlite.render(1, 0.02, "pytest", [], ["some tail"], 0, "")
    assert lines[0].endswith("no findings (see log tail)")


def test_empty_extract_on_failure_falls_back_to_tail(capsys):
    # A pytest-named command that fails without pytest-format output (the
    # framework itself missing): the report must still carry the log tail.
    prog = ("import sys; sys.stderr.write('no module named pytest\\n'); "
            "sys.exit(1)")
    code, out, _ = run(["--", sys.executable, "-c", prog, "pytest"], capsys)
    assert code == 1
    assert "(pytest) no findings (see log tail)" in out
    assert "no module named pytest" in out


def test_max_tokens_first_full_rest_one_line():
    problems, _ = parse("pytest", "pytest_fail.log")
    lines = runlite.render(1, 0.53, "pytest", problems, [], 60, "")
    assert "FAIL test_login_mfa  tests/test_auth.py:24" in lines
    assert "FAIL test_retry_count  tests/test_http.py:41" in lines
    # the second problem is exactly its one-liner: none of its detail survives
    assert "assert 3 == 5" not in "\n".join(lines)
    assert any(l.startswith("(…") for l in lines)


def test_within_budget_stays_full():
    problems, _ = parse("pytest", "pytest_fail.log")
    lines = runlite.render(1, 0.53, "pytest", problems, [], 100000, "")
    assert any("assert 3 == 5" in l for l in lines)


def test_full_log_byte_exact(tmp_path, capsys):
    dest = tmp_path / "raw.log"
    prog = "import sys; sys.stdout.buffer.write(b'alpha\\nbeta\\n')"
    code, out, _ = run(["--full-log", str(dest), "--",
                        sys.executable, "-c", prog], capsys)
    assert dest.read_bytes() == b"alpha\nbeta\n"
    assert "# raw log: %s" % dest in out


def test_header_reports_the_suppressed_log_size(capsys):
    """The report stands in for a log the caller never sees; say how big it
    was. runlite holds the whole log already, so the figure is exact - and
    it is the only honest baseline the savings hook can get for a build it
    must not re-run."""
    prog = r"import sys; sys.stdout.write('x' * 5000)"
    _, out, _ = run(["--", sys.executable, "-c", prog], capsys)
    assert "[log 5000 B]" in out.splitlines()[0]


def test_log_size_omitted_when_not_measured():
    """render() is called directly by tests and by nothing else; an absent
    measurement must not print as `[log 0 B]`, which would read as an empty
    log rather than an unmeasured one."""
    lines = runlite.render(0, 0.31, "pytest", [], [], 0, "")
    assert lines == ["# runlite: exit 0 in 0.31s (pytest) no problems"]


def test_end_to_end_fingerprint_detection(capsys):
    path = os.path.join(FIX, "pytest_fail.log")
    prog = ("import sys; sys.stdout.write(open(%r, encoding='utf-8').read()); "
            "sys.exit(1)" % path)
    code, out, _ = run(["--", sys.executable, "-c", prog], capsys)
    assert code == 1
    assert "(pytest) 2 problems" in out
    assert "FAIL test_login_mfa  tests/test_auth.py:24" in out


# ------------------------------------------------ stderr encoding (INVARIANTS)

def test_main_pins_stderr_to_utf8(tmp_path, monkeypatch):
    """runlite has no _pin_utf8 helper - main() pins both streams at entry,
    before any error can be printed. Error text carries the same non-ASCII
    punctuation as the reports and is read by the same agent."""
    import io as _io
    import sys as _sys
    saved = _sys.stdout, _sys.stderr
    try:
        _sys.stdout = _io.TextIOWrapper(_io.BytesIO(), encoding="cp1252")
        _sys.stderr = _io.TextIOWrapper(_io.BytesIO(), encoding="cp1252")
        runlite.main(["--", sys.executable, "-c", "pass"])
        assert _sys.stderr.encoding.lower().replace("-", "") == "utf8"
    finally:
        _sys.stdout, _sys.stderr = saved


# ------------------------------------------------ v0.3.1 review fixes

def _word(i):
    """A distinct word per i, with no digits: repeats that differ only by a
    number now collapse, and these ladder tests need distinct problems."""
    return "".join(chr(97 + int(c)) for c in str(i))


def _warnings_log(n):
    return "\n".join("warning: %s happened in src/a.py:%d" % (_word(i), i)
                     for i in range(n))


def test_budget_terminates_with_many_problems():
    """One line per problem is O(problems): 300 generic warnings printed
    300 lines against --max-tokens 100. The last rung now cuts the list and
    says so, and the dropped log tail is announced too."""
    # A last line that is not a problem, so the tail has news to drop.
    problems, tail = runlite.parse_generic(_warnings_log(300)
                                           + "\nlinking stage done")
    lines = runlite.render(3, 0.1, "generic", problems, tail, 100, "")
    assert runlite._tokens_of(lines) <= 100
    assert any(re.match(r"^\(… \d+ of them not listed; the raw log has "
                        r"every one", l) for l in lines)
    assert "(log tail dropped for --max-tokens 100)" in lines
    assert lines[2] == "warning: a happened in src/a.py:0"


def test_a_single_hidden_one_liner_is_shown_not_counted():
    """A 'not listed' line costs what one one-liner does; never trade one
    for the other."""
    problems, tail = runlite.parse_generic(_warnings_log(2))
    lines = runlite.render(1, 0.1, "generic", problems, [], 10, "")
    assert "warning: b happened in src/a.py:1" in lines
    assert not any("not listed" in l for l in lines)


def test_generic_one_liner_does_not_repeat_its_ref():
    problems, _ = runlite.parse_generic("error: bad thing at src/x.py:12\n")
    assert runlite._one_line(problems[0]) == \
        "error: bad thing at src/x.py:12"
    pytest_like = runlite._problem("FAIL test_a", "tests/test_a.py:3")
    assert runlite._one_line(pytest_like) == "FAIL test_a  tests/test_a.py:3"


def test_unwritable_full_log_keeps_the_report_and_exit_code(tmp_path,
                                                           capsys):
    """The command has already run: a bad --full-log path raised a
    traceback, exited 1, and lost the report."""
    blocker = tmp_path / "a-file"
    blocker.write_text("x")
    dest = blocker / "sub" / "raw.log"              # parent is a file
    code, out, err = run(["--full-log", str(dest), "--", sys.executable,
                          "-c", "print('hi'); raise SystemExit(4)"], capsys)
    assert code == 4
    assert out.startswith("# runlite: exit 4 in ")
    assert "# raw log: NOT written to %s (" % dest in out
    assert "could not write --full-log" in err


# ------------------------------------------------ v0.6.0 review fixes

def test_generic_reports_no_problems_on_exit_0():
    """`0 errors` and `error handling` were "2 problems" under exit 0."""
    log_text = ("compiled 12 files, 0 errors, 0 warnings\n"
                "error handling module loaded\n"
                "warning: cache dir missing\n")
    problems, tail = runlite.parse_generic(log_text)
    lines = runlite.render(0, 0.1, "generic", problems, tail, 0, "")
    assert lines[0].endswith("no problems")
    assert "# note: 1 log line mentions a warning" in lines


def test_language_extractor_still_drops_only_failures_on_exit_0():
    p = [runlite._problem("FAIL test_a", "t.py:1"),
         runlite._problem("warning: slow", "t.py:2")]
    lines = runlite.render(0, 0.1, "pytest", p, [], 0, "")
    assert "1 problem" in lines[0]


def test_default_budget_bounds_a_noisy_failing_run(capsys):
    """docs/decisions/0011: 3000 warning lines made a report larger than
    the log it replaced, because the default was unbounded. Distinct
    lines here, so the budget (not the collapse) is what bounds it."""
    script = ("import sys\n"
              "for n in range(3000):\n"
              "    w = ''.join(chr(97 + int(c)) for c in str(n))\n"
              "    print('warning: %s is deprecated' % w)\n"
              "sys.exit(1)\n")
    code, out, _ = run(["--", sys.executable, "-c", script], capsys)
    assert code == 1
    assert len(out) // 4 <= runlite.DEFAULT_MAX_TOKENS
    assert "for --max-tokens 2000" in out


def test_repeats_collapse_to_one_line_with_a_count(capsys):
    """A budget only capped the noise: 3000 `warning: thing N` lines still
    filled 2000 tokens with one fact. Now: one line, a count, no tail that
    repeats it."""
    script = ("import sys\n"
              "for n in range(3000):\n"
              "    print('warning: thing %d is deprecated' % n)\n"
              "sys.exit(1)\n")
    code, out, _ = run(["--", sys.executable, "-c", script], capsys)
    lines = out.splitlines()
    assert code == 1
    assert "3000 problems (1 distinct)" in lines[0]
    assert "warning: thing 0 is deprecated  (×3000 similar)" in lines
    assert "(log tail omitted: its last 20 lines repeat the problems above)" \
        in lines
    assert len(lines) <= 6


def test_distinct_problems_do_not_collapse():
    problems = [runlite._problem("FAIL test_login", "t.py:3"),
                runlite._problem("FAIL test_logout", "t.py:9")]
    lines = runlite.render(1, 0.1, "pytest", problems, [], 0, "")
    assert "2 problems" in lines[0] and "distinct" not in lines[0]
    assert "×" not in "\n".join(lines)


def test_generic_pass_keeps_a_short_tail():
    log_text = "".join("chunk %d emitted\n" % i for i in range(30)) + \
        "build finished in 2.1s\n"
    problems, tail = runlite.parse_generic(log_text)
    lines = runlite.render(0, 0.1, "generic", problems, tail, 0, "")
    assert lines[-1] == "  build finished in 2.1s"
    assert "log tail (last 3 lines)" in lines


# ------------------------------------------------- 2026-10-29 audit (wave 2)

def _no_control(text):
    return not re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", text)


def test_ansi_escapes_never_reach_the_report(capsys):
    """runlite-ansi-and-control-bytes-pass-through: a red ERROR line was
    printed with its ESC sequences intact."""
    prog = ("print('\x1b[31mERROR: red failure\x1b[0m'); "
            "raise SystemExit(1)")
    code, out, _ = run(["--", sys.executable, "-c", prog], capsys)
    assert code == 1
    assert "\x1b" not in out and _no_control(out)
    assert "ERROR: red failure" in out.splitlines()


def test_binary_output_leaves_no_control_bytes(tmp_path, capsys):
    prog = ("import sys; sys.stdout.buffer.write(bytes(range(256)) * 20); "
            "sys.exit(1)")
    dest = tmp_path / "raw.log"
    code, out, _ = run(["--full-log", str(dest), "--",
                        sys.executable, "-c", prog], capsys)
    assert code == 1
    assert _no_control(out)
    assert b"\x1b" in dest.read_bytes()  # the raw log stays raw


def test_trace_input_is_made_plain(tmp_path, capsys):
    trace = tmp_path / "t.log"
    trace.write_text("\x1b[31mTraceback (most recent call last):\x1b[0m\n"
                     '  File "app/main.py", line 3, in <module>\n'
                     "    boom()\n"
                     "\x1b[1mValueError: bad\x07\x1b[0m\n", encoding="utf-8")
    code = runlite.main(["trace", str(trace)])
    out = capsys.readouterr().out
    assert code == 0
    assert "\x1b" not in out and _no_control(out)
    assert "ValueError: bad" in out


def test_coloured_pytest_reports_like_plain(tmp_path, capsys):
    """runlite-colored-output-defeats-extractors: --color=yes turned one
    `FAIL test_a` into 9 escape-laden problems."""
    (tmp_path / "test_x.py").write_text(
        "def helper():\n    return 1\n\n\n"
        "def test_a():\n    assert helper() == 2\n\n\n"
        "def test_b():\n    assert True\n", encoding="utf-8")
    base = ["--", sys.executable, "-m", "pytest", "-q", "-p",
            "no:cacheprovider", "--rootdir", str(tmp_path),
            str(tmp_path / "test_x.py")]
    _, plain, _ = run(base, capsys)
    _, colour, _ = run(base + ["--color=yes"], capsys)
    assert "1 problem " in colour.splitlines()[0]
    assert "\x1b" not in colour
    assert any(l.startswith("FAIL test_a") for l in colour.splitlines())
    assert colour.splitlines()[1:] == plain.splitlines()[1:]


def test_fold_never_merges_different_files(capsys):
    """runlite-fold-merges-errors-from-different-files: v1/v2 folded into
    one line and api/v2/views.py was named nowhere."""
    prog = ("print('api/v1/views.py:10: error: name \"y\" is not defined')\n"
            "print('api/v2/views.py:10: error: name \"y\" is not defined')\n"
            "print('api/a.py:10: error: name \"y\" is not defined')\n"
            "print('api/b.py:10: error: name \"y\" is not defined')\n"
            "raise SystemExit(1)\n")
    code, out, _ = run(["--", sys.executable, "-c", prog], capsys)
    assert code == 1
    assert "4 problems" in out.splitlines()[0]
    assert "distinct" not in out.splitlines()[0]
    for path in ("api/v1/views.py", "api/v2/views.py", "api/a.py",
                 "api/b.py"):
        assert path in out
    assert "×" not in out


def test_same_file_repeats_still_fold():
    problems = [runlite._problem("src/mod0.py:%d: error: thing %d" % (n, n))
                for n in range(50)]
    problems += [runlite._problem("src/mod1.py:3: error: thing 3")]
    lines = runlite.render(1, 0.1, "generic", problems, [], 0, "")
    assert "51 problems (2 distinct)" in lines[0]
    assert "src/mod0.py:0: error: thing 0  (×50 similar)" in lines
    assert "src/mod1.py:3: error: thing 3" in lines


def test_generic_ignores_non_error_words_on_failing_run(capsys):
    """runlite-generic-flags-non-errors-on-failing-run: four chatter lines
    became the problems and the real `cp` failure sat in the tail."""
    prog = ("print('Checking error-handling module ... ok')\n"
            "print('Configured failover: enabled')\n"
            "print('Summary: 42 passed, 0 failed, 0 errors, no warnings')\n"
            "print('assertions enabled')\n"
            "print(\"cp: cannot stat 'build/app.bin': No such file or "
            "directory\")\n"
            "raise SystemExit(1)\n")
    code, out, _ = run(["--", sys.executable, "-c", prog], capsys)
    assert code == 1
    assert "no findings (see log tail)" in out.splitlines()[0]
    assert "  cp: cannot stat 'build/app.bin': No such file or directory" \
        in out.splitlines()


def test_generic_still_catches_real_error_lines():
    # runlite wraps every build: a missed error costs more than a noisy one.
    real = ["error: linker command failed", "ERROR: build broke",
            "src/a.c:3: error: x", "Traceback (most recent call last):",
            "TypeError: bad operand", "java.lang.RuntimeException: boom",
            "FAILED tests/test_x.py::test_a", "--- FAIL: TestX (0.00s)",
            "thread 'main' panicked at src/main.rs:2:5",
            "fatal: not a git repository", "AssertionError",
            "Assertion `x > 0' failed.", "1 failed, 0 errors",
            "make: *** [all] Error 2", "warning: unused variable",
            "DeprecationWarning: old api", "error[E0425]: cannot find",
            "2 errors generated.", "tests errored", "test failures: 3"]
    for line in real:
        assert runlite._errorish(line), line
    noise = ["Checking error-handling module ... ok",
             "Configured failover: enabled",
             "Summary: 42 passed, 0 failed, 0 errors, no warnings",
             "assertions enabled", "a mirror of terror"]
    for line in noise:
        assert not runlite._errorish(line), line


def test_usage_errors_exit_125(capsys):
    """runlite-usage-errors-exit-2: a flag error exited 2, which a caller
    cannot tell from a wrapped command that exited 2."""
    for argv in (["--max-tokens", "abc", "--", sys.executable, "-c", "pass"],
                 ["--bogus", "--", sys.executable, "-c", "pass"],
                 ["trace", "--bogus"]):
        try:
            code = runlite.main(argv)
        except SystemExit as exc:
            code = exc.code
        err = capsys.readouterr().err
        assert code == 125, argv
        assert "error:" in err and "usage:" in err
