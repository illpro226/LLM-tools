"""pytest plugin: run tokq's own test file, unedited, against another executable.

    TOKQ_BIN=/path/to/binary PYTHONPATH=experiments/tokq-blood/tests \
        python3 -m pytest -p tokq_shim tools/tokq/tests/test_tokq.py

It registers a stand-in `tokq` module before the tests import the real one. The
stand-in's `main(argv)` runs $TOKQ_BIN and replays its output and exit code, so
every assertion runs as written. Tests that reach into the Python module have
nothing to reach for; they are skipped by name below, each with the test in
`test_binary.py` that covers the same behaviour through the command line.
"""

import os
import subprocess
import sys
import types

import pytest

BIN = os.path.abspath(os.environ["TOKQ_BIN"])

NOT_APPLICABLE = {
    "test_tiktoken_real_counts":
        "the port has no tiktoken path (also skips for Python without tiktoken)",
    "test_fallback_startup_under_100ms":
        "times tokq.py itself; see test_binary.py::test_startup_under_100ms",
    "test_pin_utf8_covers_stderr":
        "calls tokq._pin_utf8; see test_binary.py::test_output_is_utf8_in_any_locale",
    "test_walk_skips_a_file_that_cannot_be_statted":
        "calls tokq._walk; see test_binary.py::test_walk_skips_a_file_that_cannot_be_statted",
}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    # sys.stdin is the test's fake when it has one; only `-` reads it.
    data = sys.stdin.buffer.read() if "-" in argv else b""
    done = subprocess.run([BIN, *argv], input=data, capture_output=True)
    sys.stdout.write(done.stdout.decode("utf-8"))
    err = done.stderr.decode("utf-8")
    sys.stderr.write(err)
    if err.startswith("usage: "):  # argparse leaves through SystemExit
        raise SystemExit(done.returncode)
    return done.returncode


module = types.ModuleType("tokq")
module.main = main
module.BYTES_PER_TOKEN = 3.7
sys.modules["tokq"] = module


def pytest_collection_modifyitems(items):
    for item in items:
        reason = NOT_APPLICABLE.get(item.name)
        if reason:
            item.add_marker(pytest.mark.skip(reason="not applicable: " + reason))
