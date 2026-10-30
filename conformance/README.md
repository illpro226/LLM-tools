# conformance/

Cross-tool tests for code that is copied between tools on purpose
(`docs/decisions/0012`). Each test loads every copy and fails when they
disagree on the same input.

- `test_js_scanners.py`: the JS/TS scanner in xread, repomap, repoindex and
  codediff. To add a case, put it in `CORPUS`. A difference that is accepted
  goes in `KNOWN_DIVERGENT`, with the reason.

Run: `cd conformance && python -m pytest`, or `python scripts/test_all.py
conformance`.
