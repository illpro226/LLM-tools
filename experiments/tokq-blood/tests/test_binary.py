"""Command-line versions of the tokq tests that call Python internals.

Runs against $TOKQ_BIN. To run them against the Python tool, point TOKQ_BIN at
tools/tokq/tokq.py (it is executable).
"""

import os
import subprocess
import time

import pytest

BIN = os.path.abspath(os.environ["TOKQ_BIN"])


def run(*argv, env=None):
    return subprocess.run([BIN, *argv], capture_output=True,
                          env={**os.environ, **(env or {})})


def test_startup_under_100ms(tmp_path):
    path = tmp_path / "plain.txt"
    path.write_text("x" * 100)

    def timed():
        start = time.perf_counter()
        assert run("--tokenizer", "heuristic", str(path)).returncode == 0
        return time.perf_counter() - start

    assert min(timed() for _ in range(3)) < 0.1


@pytest.mark.parametrize("locale", ["C", "C.UTF-8", "POSIX"])
def test_output_is_utf8_in_any_locale(tmp_path, locale):
    env = {"LC_ALL": locale, "LANG": locale}
    missing = run(str(tmp_path / "n\u00e9ant.txt"), env=env)
    assert missing.returncode == 2
    assert "n\u00e9ant.txt" in missing.stderr.decode("utf-8")

    (tmp_path / "\u00e9t\u00e9.min.js").write_text("x")
    found = run("lint", str(tmp_path), env=env)
    assert "\u00e9t\u00e9.min.js  (0 tokens) \u2014 minified" in found.stdout.decode("utf-8")


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores permissions")
def test_walk_skips_a_file_that_cannot_be_statted(tmp_path):
    (tmp_path / "ok.txt").write_text("a" * 37)
    locked = tmp_path / "locked"
    locked.mkdir()
    (locked / "gone.txt").write_text("b" * 37)
    locked.chmod(0o444)  # names can be listed, files can't be stat'ed
    try:
        out = run("dir", str(tmp_path)).stdout.decode("utf-8")
    finally:
        locked.chmod(0o755)
    assert ": 10 tokens across 1 files" in out
    assert "ok.txt" in out and "gone.txt" not in out


def test_tiktoken_request_is_refused(tmp_path):
    path = tmp_path / "plain.txt"
    path.write_text("x")
    done = run("--tokenizer", "tiktoken", str(path))
    assert done.returncode == 1
    assert b"tiktoken is not importable" in done.stderr
