# structo Status

Implemented (v0.9.1) and passing tests.

- `structo.py` — single-file CLI printing the schema and shape of a data
  file instead of its content. Formats: JSON, JSONL, YAML (via PyYAML —
  the one optional dependency, with a clear error if absent), TOML, CSV,
  TSV, XML, generic log. Detection by extension, else content sniffing,
  or `--format`; the header states which. `-` (or no FILE, with input
  piped in) reads stdin, spooled to a private temp file so every mode
  works on it; messages name it `<stdin>`. An empty sniffed file exits
  2 rather than reading as JSON, and a first line that parses as JSON
  (`["a"]`, `[1]`) is not taken for a TOML table header.
- Streaming throughout (ADR-001): JSON via an incremental event tokenizer
  (no `json.load` on whole files), JSONL per record, YAML via the PyYAML
  event API, CSV per row, logs per line, XML via `iterparse` with element
  clearing. TOML is the single exception (ADR-008): `tomllib` has no
  event API, so the document is parsed whole — config-sized by
  construction. Memory is O(schema + samples) — test-enforced with
  tracemalloc on a generated ~25 MB JSONL (peak < 15 MB asserted).
- JSON/YAML/JSONL/TOML: merged schema with types, optionality percentages
  (key presence / parent object instances), array length stats (always
  exact); array *elements* beyond `--sample N` (default 10) are not
  aggregated and the line carries a `~` marker (ADR-003 — sampling is
  first-N, deterministic, no RNG). One or two example values per scalar,
  bools included (`e.g. true`) unless seen both ways. YAML scalars are typed by PyYAML's own
  resolver, so `yes`/`off`/`TRUE` are bools and dates are `datetime`,
  as `yaml.safe_load` returns them. Aliases replay the anchored node and
  `<<` merge keys merge (explicit keys win, merged keys listed after them),
  so `b: *x` has x's schema; recording and replay are capped
  (`YAML_ANCHOR_CAP`, `YAML_REPLAY_CAP`), past which an alias falls back
  to the pseudo-type `alias`, so an alias bomb stays bounded.
- CSV/TSV: per-column type, null rate, min/max (numeric or lexicographic;
  omitted for booleans), cardinality (bounded distinct counter, `~` past
  256), exactly 3 sample rows. A `.csv` whose header has `;` and no `,`
  is read `;`-delimited (header says so). Rows whose field count differs
  from the header's get a `ragged:` line; names and cells holding control
  characters print JSON-escaped, and an unterminated header quote is
  noted.
- Logs: timestamp format (iso-8601/syslog/clf/epoch), exact line count,
  top message templates (numbers/hex/uuids/quoted strings normalized;
  `<hex>` needs an a-f letter, so long decimal ids stay `<n>`;
  bounded table), first/last lines with `path:line` refs.
- `--path a.b[0].c` zooms into a JSON/YAML/TOML subtree (per record for
  JSONL; a leading `[N]` picks JSONL record N instead — ADR-004);
  unmatched paths and out-of-range records exit 2. `[-1]` is the last
  record (ring buffer of the trailing |N|, so streaming holds); a negative
  index anywhere else is refused with the reason, since arrays inside a
  document have no known length until they close. A key holding `.` or
  `[` is quoted: `a["b.c"]` (JSON escapes) or `a['b.c']`. A key repeated
  within one object counts once (first value described) and the header
  says how many repeats there were.
- `--raw` prints the exact value at `--path` instead of a schema:
  strings verbatim, everything else as JSON. Still streaming — JSONL
  parses one line, JSON uses a full-fidelity tokenizer mode that
  materializes only the target subtree. With `--max-tokens` it refuses
  (exit 2) rather than truncates (ADR-004).
- `--select f1,f2` prints one TSV row per record instead of a schema —
  header line of the field specs, then the values (ADR-005). Records are
  jsonl lines, a top-level JSON array / YAML sequence or the array at
  `--path`, or CSV/TSV data rows; fields use the `--path` grammar
  (`a.b`, `tags[0]`). Missing fields are empty cells, JSON `null` renders
  `null`, containers render as compact JSON, and tabs/newlines inside
  values become spaces so a row is always one row. Line endings are `\n`
  on every platform. Streams like everything else (memory O(one record)).
  With `--max-tokens` it refuses (exit 2) rather than drops records, and
  measures before printing so nothing partial reaches stdout. Aggregation
  is deliberately absent — pipe to `awk`/`sort`:
  `structo events.jsonl --select tool,bytes | awk -F'\t' 'NR>1{s[$1]+=$2}...'`
- `--max-tokens N` (bytes/4) degrades by whole levels: drop
  examples/sample rows → collapse deep nesting and distribution detail →
  top-level structure only (never dropped).
- `--max-tokens` defaults to 2000 for schema output rather than unbounded
  (ADR-006, docs/decisions/0005). `--select` and `--raw` are exempt from
  the *default* but not from an explicit cap, so piping to `awk`/`sort`
  keeps working; `--max-tokens 0` restores unbounded output everywhere.
- The ladder ends in sibling-key caps (100/40/15/5 with `… (+N more
  keys)`), so a very wide record still fits a budget — depth levels alone
  bottomed out at one line per top-level key (ADR-006).
- Text reads decode as `utf-8-sig`, so a leading byte-order mark (Excel
  "CSV UTF-8", PowerShell 5) is dropped instead of corrupting the first
  CSV header or JSONL record; non-utf-8 TOML, malformed YAML, CSV errors
  and unreadable files are one-line errors with exit 2, not tracebacks.
  A CSV cell of any length is read (the 128 KiB default limit is lifted).
- Usage errors (argparse, exit 2): `--sample` below 1, a negative
  `--max-tokens`, an empty `--select`. A CSV/TSV `--select` field naming
  no header column exits 2 and lists the columns.
- Tests: `tests/test_structo.py` (134 tests) over one committed fixture
  per format plus the generated large files (slow-marked).

Not done / later: XML has no `--path` zoom and no `--select`; no
Parquet/compressed inputs; YAML support requires PyYAML (yaml tests skip
without it). Aggregation (`--group-by`/`--sum`) is a decided no, not a
backlog item (ADR-005).
