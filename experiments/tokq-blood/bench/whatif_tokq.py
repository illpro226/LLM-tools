"""tokq.py with its binary check done by C-level `bytes` methods.

Used only by bench.py, to separate what the language gains from what the
algorithm gains. It imports tools/tokq/tokq.py and swaps one function; nothing
in tools/ changes. Output is identical (bench.py checks).

The other per-byte loop, the one in `_shannon_entropy`, stays: counting with
`bytes.count`, `collections.Counter` or a sort was slower than the plain loop.
"""

import os
import sys

sys.path.insert(0, os.environ["TOKQ_DIR"])

import tokq  # noqa: E402

_TEXT = bytes(b for b in range(256) if 32 <= b < 127 or b in (9, 10, 13) or b >= 128)


def _looks_binary(probe):
    if not probe:
        return False
    if b"\0" in probe:
        return True
    return len(probe.translate(None, _TEXT)) / len(probe) > 0.30


tokq._looks_binary = _looks_binary

if __name__ == "__main__":
    sys.exit(tokq.main())
