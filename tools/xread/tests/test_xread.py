import io
import os
import re
import sys

import xread

FIX = os.path.join(os.path.dirname(__file__), "fixtures")


def fx(name):
    return os.path.join(FIX, name)


_LINECACHE = {}


def lineno(name, needle, nth=1):
    """1-indexed line of the nth occurrence of needle in a fixture."""
    path = fx(name)
    if path not in _LINECACHE:
        with open(path, encoding="utf-8") as fh:
            _LINECACHE[path] = fh.read().splitlines()
    hits = [i for i, l in enumerate(_LINECACHE[path], 1) if needle in l]
    return hits[nth - 1]


def run(argv, capsys):
    code = xread.main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def header(name, start, end):
    return "== %s:%d-%d ==" % (fx(name), start, end)


def headers_in(out):
    return [l for l in out.splitlines()
            if l.startswith("== ") and l.endswith(" ==")]


# ------------------------------------------------------------- symbol mode

def test_symbol_top_level_python(capsys):
    code, out, _ = run([fx("sample.py"), "--symbol", "hypot"], capsys)
    assert code == 0
    start = lineno("sample.py", "# Compute the hypotenuse")
    end = lineno("sample.py", "return math.sqrt")
    assert out.splitlines()[0] == header("sample.py", start, end)
    assert "def hypot(a, b):" in out
    assert "# Used by the query-mode tests." in out   # attached comment
    assert "def _cache" not in out


def test_symbol_nested_python_with_decorator_and_comment(capsys):
    code, out, _ = run([fx("sample.py"), "--symbol", "Greeter.greet"], capsys)
    assert code == 0
    start = lineno("sample.py", "# The main entry point")
    end = lineno("sample.py", 'return "hola')
    assert out.splitlines()[0] == header("sample.py", start, end)
    assert "@_cache" in out
    assert "greet_async" not in out


def test_symbol_bare_name_resolves_when_unique(capsys):
    code, out, _ = run([fx("sample.py"), "--symbol", "greet_async"], capsys)
    assert code == 0
    assert "async def greet_async" in out


def test_symbol_unknown_errors(capsys):
    code, out, err = run([fx("sample.py"), "--symbol", "nope"], capsys)
    assert code == 2
    assert out == ""
    assert "symbol not found: nope" in err


def test_symbol_ambiguous_lists_candidates(capsys):
    code, _, err = run([fx("sample.py"), fx("sample.ts"),
                        "--symbol", "greet"], capsys)
    assert code == 2
    assert "ambiguous symbol greet" in err
    assert "sample.py" in err and "sample.ts" in err


def test_symbol_exact_qualname_in_both_files(capsys):
    code, out, _ = run([fx("sample.py"), fx("sample.ts"),
                        "--symbol", "Greeter.greet"], capsys)
    assert code == 0
    assert len(headers_in(out)) == 2
    assert "def greet(self, name):" in out
    assert "greet(target: Greetable): string {" in out


def test_symbol_typescript_class(capsys):
    code, out, _ = run([fx("sample.ts"), "--symbol", "Greeter"], capsys)
    assert code == 0
    start = lineno("sample.ts", "export class Greeter")
    end = lineno("sample.ts", "}", 8)  # class-closing brace
    first = out.splitlines()[0]
    assert first.startswith("== %s:%d-" % (fx("sample.ts"), start))
    assert "constructor(language" in out
    assert "static default(): Greeter {" in out
    assert "export default function farewell" not in out


def test_symbol_typescript_arrow_const_and_interface(capsys):
    code, out, _ = run([fx("sample.ts"), "--symbol", "shout"], capsys)
    assert code == 0
    assert "export const shout = (text: string): string => {" in out
    assert out.strip().endswith("};")

    code, out, _ = run([fx("sample.ts"), "--symbol", "Greetable"], capsys)
    assert code == 0
    assert "export interface Greetable {" in out
    assert "greet(): string;" in out


def test_symbol_typescript_method_with_attached_comment(capsys):
    code, out, _ = run([fx("sample.ts"), "--symbol", "Greeter.greet"], capsys)
    assert code == 0
    start = lineno("sample.ts", "// The main entry point")
    end = lineno("sample.ts", "return `hola, ${target.name}`;") + 1
    assert out.splitlines()[0] == header("sample.ts", start, end)


def test_symbol_prisma_model_with_attached_comment(capsys):
    code, out, _ = run([fx("schema.prisma"), "--symbol", "Book"], capsys)
    assert code == 0
    start = lineno("schema.prisma", "// A book of scripture.")
    end = lineno("schema.prisma", "verses Verse[]") + 1
    assert out.splitlines()[0] == header("schema.prisma", start, end)
    assert "model Book {" in out
    assert "model Verse" not in out


def test_symbol_prisma_braces_in_strings_and_comments(capsys):
    # `@default("{}")` and a `//` inside a datasource URL string must not
    # derail the block scanner.
    code, out, _ = run([fx("schema.prisma"), "--symbol", "Verse"], capsys)
    assert code == 0
    assert 'text   String @default("{}")' in out
    assert out.strip().endswith("}")
    assert "enum Testament" not in out

    code, out, _ = run([fx("schema.prisma"), "--symbol", "db"], capsys)
    assert code == 0
    assert 'url      = env("DATABASE_URL")' in out


def test_symbol_prisma_enum_and_generator(capsys):
    code, out, _ = run([fx("schema.prisma"), "--symbol", "Testament"],
                       capsys)
    assert code == 0
    assert "OLD" in out and "NEW" in out

    code, out, _ = run([fx("schema.prisma"), "--symbol", "client"], capsys)
    assert code == 0
    assert 'provider = "prisma-client-js"' in out


def test_symbol_rust_struct_with_doc_and_attribute(capsys):
    # known-issue xread-symbol-and-codediff-skip-rust
    code, out, _ = run([fx("sample.rs"), "--symbol", "Document"], capsys)
    assert code == 0
    start = lineno("sample.rs", "/// A parsed document.")
    end = lineno("sample.rs", "label: &'static str,") + 1
    assert out.splitlines()[0] == header("sample.rs", start, end)
    assert "#[derive(Debug, Clone)]" in out
    assert "pub fn new" not in out.split("pub struct Document")[0]


def test_symbol_rust_method_and_noise_in_body(capsys):
    # Char literals ('{', '"'), a raw string, and nested block comments hold
    # braces that must not move the span end.
    code, out, _ = run([fx("sample.rs"), "--symbol", "Document.new"], capsys)
    assert code == 0
    start = lineno("sample.rs", "/// Build one.")
    end = lineno("sample.rs", "Document { text: text.to_string()") + 1
    assert out.splitlines()[0] == header("sample.rs", start, end)
    assert out.rstrip().endswith("}")


def test_symbol_rust_multiline_signature_and_where(capsys):
    code, out, _ = run([fx("sample.rs"), "--symbol", "Document.len"], capsys)
    assert code == 0
    assert "where" in out and "self.text.len()" in out
    assert out.rstrip().endswith("}")
    assert "impl<T" not in out


def test_symbol_rust_braceless_items(capsys):
    for name, needle in (("Marker", "pub struct Marker;"),
                         ("Pair", "u32,"), ("LIMIT", "pub const LIMIT"),
                         ("NAMES", '"b}",')):
        code, out, _ = run([fx("sample.rs"), "--symbol", name], capsys)
        assert code == 0, name
        assert needle in out, name
        assert "pub enum Kind" not in out, name


def test_symbol_rust_impl_named_for_its_type(capsys):
    # `impl<T> Render for Wrapper<T>` is Wrapper's impl, not Render's.
    code, out, _ = run([fx("sample.rs"), "--symbol", "Wrapper.render"],
                       capsys)
    assert code == 0
    assert 'format!("{:?}", self.0)' in out
    assert len(headers_in(out)) == 1


def test_symbol_rust_nested_mod_macro_and_async_fn(capsys):
    for name, needle in (("inner.deep", "pub fn deep"),
                         ("twice", "($e, $e)"),
                         ("spawn", "pub async unsafe fn spawn")):
        code, out, _ = run([fx("sample.rs"), "--symbol", name], capsys)
        assert code == 0, name
        assert needle in out, name


def test_symbol_unsupported_filetype_errors(tmp_path, capsys):
    target = tmp_path / "notes.txt"
    target.write_text("hello\n")
    code, _, err = run([str(target), "--symbol", "x"], capsys)
    assert code == 2
    assert "unsupported file type" in err


# ------------------------------------------------------- lines/scope mode

def test_lines_raw_range(capsys):
    code, out, _ = run([fx("sample.py"), "--lines", "10-12"], capsys)
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == header("sample.py", 10, 12)
    assert len(lines) == 4  # header + exactly three lines


def test_lines_scope_expands_to_enclosing_function(capsys):
    mid = lineno("sample.py", 'if self.language == "en":')
    code, out, _ = run([fx("sample.py"), "--lines",
                        "%d-%d" % (mid, mid), "--scope"], capsys)
    assert code == 0
    start = lineno("sample.py", "# The main entry point")
    end = lineno("sample.py", 'return "hola')
    assert out.splitlines()[0] == header("sample.py", start, end)
    assert "def greet(self, name):" in out


def test_lines_outside_any_symbol_stays_raw(capsys):
    code, out, _ = run([fx("sample.py"), "--lines", "3-5", "--scope"], capsys)
    assert code == 0
    assert out.splitlines()[0] == header("sample.py", 3, 5)


def test_lines_past_eof_errors(capsys):
    code, _, err = run([fx("sample.py"), "--lines", "9000"], capsys)
    assert code == 2
    assert "past end of file" in err


# -------------------------------------------------------------- query mode

def test_query_top_block_first_and_deterministic(capsys):
    code, out1, _ = run([fx("big.py"), "--query", "needle alpha"], capsys)
    assert code == 0
    first = out1.splitlines()[0]
    start = lineno("big.py", "def block_17(x):")
    assert first.startswith("== %s:%d-" % (fx("big.py"), start))
    _, out2, _ = run([fx("big.py"), "--query", "needle alpha"], capsys)
    assert out1 == out2


def test_query_blocks_are_whole_functions(capsys):
    code, out, _ = run([fx("sample.py"), "--query", "greeting language",
                        "--top", "1"], capsys)
    assert code == 0
    body = out.splitlines()
    # the excerpt is one whole top-level block: header then a full class/def
    assert body[0].startswith("== %s:" % fx("sample.py"))
    m = re.match(r"^== .*:(\d+)-(\d+) ==$", body[0])
    assert len(body) == 1 + int(m.group(2)) - int(m.group(1)) + 1


def test_query_no_hits_says_so_and_exits_1(capsys):
    """Was: empty stdout, exit 0 — indistinguishable from a broken tool."""
    code, out, _ = run([fx("sample.py"), "--query", "zzzznohit"], capsys)
    assert code == 1
    assert out.strip() == 'no blocks match "zzzznohit" in %s' % fx("sample.py")


def test_query_markdown_blocks_tile_the_file():
    # known-issue xread-query-returns-whole-markdown-file: the H1 section
    # spans the whole doc; as a query block it must be clamped at the next
    # heading so blocks partition the file instead of nesting.
    path, lines, symbols = xread.load([fx("doc.md")])[0]
    spans = sorted((a, b) for _, _, a, b
                   in xread._query_blocks(0, path, lines, symbols))
    assert (1, len(lines)) not in spans   # no whole-file block
    assert (5, 15) in spans               # ## Install section, intact
    covered_to = 0
    for a, b in spans:                    # no gaps, no overlap
        assert a == covered_to + 1
        covered_to = b
    assert covered_to == len(lines)


def test_query_markdown_all_keywords_beat_repeated_one(capsys):
    # A section matching every query word must outrank both a section
    # repeating one common word and an intro matching only inside longer
    # words ("building" is not a hit for "build").
    code, out, _ = run([fx("rank.md"), "--query", "suggested build order",
                        "--top", "1"], capsys)
    assert code == 0
    start = lineno("rank.md", "## Suggested build order")
    assert headers_in(out) == [header("rank.md", start, 11)]


def test_query_markdown_returns_section_not_whole_file(capsys):
    code, out, _ = run([fx("doc.md"), "--query", "install"], capsys)
    assert code == 0
    assert "make install" in out          # the ## Install section is there
    heads = headers_in(out)
    assert header("doc.md", 1, 27) not in heads   # not the whole file
    assert "Nothing yet." not in out              # ## FAQ (no hits) is not


def test_query_markdown_pulls_in_short_fenced_sibling(capsys):
    # known-issue xread-query-misses-adjacent-code-block: the fenced
    # payload sits in a short "### Error" section right above the
    # "### Error Codes" section the keywords land in — the match must
    # extend back over it.
    code, out, _ = run([fx("api.md"),
                        "--query", "error envelope error codes NOT_FOUND",
                        "--top", "1"], capsys)
    assert code == 0
    start = lineno("api.md", "### Error")           # the sibling
    end = lineno("api.md", "### Success") - 1
    assert headers_in(out) == [header("api.md", start, end)]
    assert '"code": "STRING"' in out                # the fenced envelope


def test_query_markdown_prose_sibling_stays_out(capsys):
    # A preceding sibling without a fence is scored on its own merits,
    # never padded in (rank.md: ## Deployment above ## Suggested build
    # order) — see test_query_markdown_all_keywords_beat_repeated_one.
    code, out, _ = run([fx("rank.md"), "--query", "suggested build order",
                        "--top", "1"], capsys)
    assert code == 0
    assert "## Deployment" not in out


# ------------------------------------------------------ markdown mode

def test_headings_outline(capsys):
    code, out, _ = run([fx("doc.md"), "--headings"], capsys)
    assert code == 0
    got = out.splitlines()
    path = fx("doc.md")
    assert got == [
        "%s:%d  # Sample Doc" % (path, lineno("doc.md", "# Sample Doc")),
        "%s:%d  ## Install" % (path, lineno("doc.md", "## Install")),
        "%s:%d  ## Usage" % (path, lineno("doc.md", "## Usage")),
        "%s:%d  ### Advanced Usage"
        % (path, lineno("doc.md", "### Advanced Usage")),
        "%s:%d  ## FAQ" % (path, lineno("doc.md", "## FAQ")),
    ]
    assert "not a heading" not in out


def test_headings_outlines_a_code_file(capsys):
    """"What's in this file?" is the precondition for --symbol — you can't
    ask for a symbol whose name you don't know. This used to be a gap:
    --headings deflected to repomap, which takes only directories."""
    code, out, _ = run([fx("sample.py"), "--headings"], capsys)
    assert code == 0
    path = fx("sample.py")
    got = out.splitlines()
    # Module-level constants lead the outline, in source order: they are
    # part of "what's in this file" and, until v0.4.2, their absence here
    # was the only hint a reader got that --symbol would fail on them.
    assert got[0] == "%s:5  constant GREETING [5-5]" % path
    assert "%s:8  function hypot [8-12]" % path in got
    assert "class Greeter [33-48]" in out
    # nesting is indentation, not a repeated qualified name
    assert "%s:36    function __init__ [36-37]" % path in got
    assert "Greeter.__init__" not in out


def test_code_outline_names_are_valid_symbol_arguments(capsys):
    """The outline exists to feed --symbol, so every name it prints must
    resolve."""
    _, out, _ = run([fx("sample.py"), "--headings"], capsys)
    names = [l.split("]")[0].rsplit("[", 1)[0].split()[-1]
             for l in out.splitlines()]
    assert "greet" in names and "Greeter" in names
    for name in names:
        code, body, err = run([fx("sample.py"), "--symbol", name], capsys)
        assert code == 0, "%s did not resolve: %s" % (name, err)


def test_headings_rejects_unparseable_file(capsys, tmp_path):
    target = tmp_path / "notes.txt"
    target.write_text("plain text\n", encoding="utf-8")
    code, _, err = run([str(target), "--headings"], capsys)
    assert code == 2
    assert "xread can parse" in err


def test_markdown_section_extraction(capsys):
    code, out, _ = run([fx("doc.md"), "--symbol", "Usage"], capsys)
    assert code == 0
    start = lineno("doc.md", "## Usage")
    end = lineno("doc.md", "## FAQ") - 1
    assert out.splitlines()[0] == header("doc.md", start, end)
    assert "### Advanced Usage" in out     # subsection included
    assert "## FAQ" not in out


def test_markdown_fenced_hash_not_a_heading(capsys):
    code, out, _ = run([fx("doc.md"), "--symbol", "Install"], capsys)
    assert code == 0
    assert "# this is not a heading" in out  # body text, not a boundary


# ------------------------------------------------- merging and elision

def test_elision_marker_between_excerpts(capsys):
    code, out, _ = run([fx("sample.py"), "--symbol", "hypot",
                        "--symbol", "farewell"], capsys)
    assert code == 0
    hypot_end = lineno("sample.py", "return math.sqrt")
    farewell_start = lineno("sample.py", "def farewell(name):")
    gap = farewell_start - hypot_end - 1
    assert "… %d lines elided …" % gap in out.splitlines()


def test_overlapping_regions_merge_without_duplication(capsys):
    code, out, _ = run([fx("sample.py"), "--symbol", "Greeter",
                        "--symbol", "Greeter.greet"], capsys)
    assert code == 0
    assert len(headers_in(out)) == 1                  # one merged excerpt
    assert out.count("def greet(self, name):") == 1   # no duplicated lines
    assert "elided" not in out


def test_multi_file_groups_in_argument_order(capsys):
    code, out, _ = run([fx("sample.ts"), fx("sample.py"),
                        "--lines", "1-2"], capsys)
    assert code == 0
    lines = out.splitlines()
    assert lines[0] == header("sample.ts", 1, 2)
    assert lines[3] == ""                             # blank between groups
    assert lines[4] == header("sample.py", 1, 2)


# ------------------------------------------------------------- token cap

def test_budget_drops_lowest_score_blocks_first(capsys):
    code, full, _ = run([fx("big.py"), "--query", "total", "--top", "5"],
                        capsys)
    assert len(headers_in(full)) == 5
    code, out, _ = run([fx("big.py"), "--query", "total", "--top", "5",
                        "--max-tokens", "150"], capsys)
    assert code == 0
    kept = len(headers_in(out))
    assert 1 <= kept < 5
    assert "(dropped for --max-tokens:" in out
    top_header = full.splitlines()[0]
    assert top_header in out                          # best block survives


def test_budget_trims_single_excerpt_at_blank_boundary(capsys):
    code, out, _ = run([fx("big.py"), "--symbol", "big_table",
                        "--max-tokens", "100"], capsys)
    assert code == 0
    lines = out.splitlines()
    m = re.match(r"^== .*:(\d+)-(\d+) ==$", lines[0])
    start, end = int(m.group(1)), int(m.group(2))
    orig_end = lineno("big.py", "return w40")
    assert end < orig_end
    assert any("more lines elided (--max-tokens)" in l for l in lines)
    # the cut is at a chunk boundary: the source line after `end` is blank
    with open(fx("big.py"), encoding="utf-8") as fh:
        src = fh.read().splitlines()
    assert src[end].strip() == ""
    # no mid-statement cut: every body line is a real source line
    assert lines[-2] == src[end - 1]


def test_budget_never_cuts_symbol_mid_body_when_it_fits(capsys):
    code, out, _ = run([fx("sample.py"), "--symbol", "hypot",
                        "--max-tokens", "1000"], capsys)
    assert code == 0
    assert "return math.sqrt(a * a + b * b)" in out
    assert "elided" not in out


def _pad_file(path, n):
    path.write_text(
        "\n".join("x_%d = %d  # padding padding padding padding" % (i, i)
                  for i in range(n)), encoding="utf-8")


# ------------------------------------------- default token cap (ADR-005)

def _est(out):
    return len(out.rstrip("\n").encode("utf-8")) // 4 + 1


def test_default_max_tokens_is_on():
    """An excerpt tool that can still emit an unbounded region unasked is
    only excerpting by luck."""
    assert xread.DEFAULT_MAX_TOKENS > 0


def test_default_budget_caps_a_large_excerpt(tmp_path, capsys):
    big = tmp_path / "big_pad.py"
    _pad_file(big, 4000)
    code, out, err = run([str(big), "--lines", "1-4000"], capsys)
    assert code == 0, err
    assert _est(out) <= xread.DEFAULT_MAX_TOKENS
    assert "elided" in out          # and it says what it took away


def test_max_tokens_zero_restores_unbounded_output(tmp_path, capsys):
    big = tmp_path / "big_pad.py"
    _pad_file(big, 4000)
    _, capped, _ = run([str(big), "--lines", "1-4000"], capsys)
    code, unbounded, err = run(
        [str(big), "--lines", "1-4000", "--max-tokens", "0"], capsys)
    assert code == 0, err
    assert len(unbounded) > len(capped)


def test_small_excerpt_is_untouched_by_the_default(tmp_path, capsys):
    """The default must be invisible for ordinary calls - a cap that
    reshapes everyday output is just a different kind of noise."""
    small = tmp_path / "small.py"
    small.write_text("def f():\n    return 1\n", encoding="utf-8")
    _, deflt, _ = run([str(small), "--symbol", "f"], capsys)
    _, unbounded, _ = run(
        [str(small), "--symbol", "f", "--max-tokens", "0"], capsys)
    assert deflt == unbounded


# ------------------------------------------------- default mode (no flag)

def test_no_mode_defaults_to_headings(capsys):
    """A bare `xread FILE` outlines the file instead of erroring.

    docs/known-issues/xread-bare-file-call-errors-instead-of-defaulting.md:
    naming a file is the first call a reader makes, before they have a
    symbol name to ask for.
    """
    bare_code, bare_out, bare_err = run([fx("sample.py")], capsys)
    flag_code, flag_out, _ = run([fx("sample.py"), "--headings"], capsys)
    assert bare_code == 0
    assert bare_out == flag_out
    assert "no mode given" in bare_err


def test_no_mode_announces_on_stderr_not_stdout(capsys):
    """The notice must not pollute the budgeted payload."""
    _, out, err = run([fx("sample.py")], capsys)
    assert "no mode given" not in out
    assert "no mode given, showing --headings" in err


def test_no_mode_respects_max_tokens(capsys):
    """The default is a real mode, budget included - not an escape hatch."""
    code, out, _ = run([fx("sample.py"), "--max-tokens", "0"], capsys)
    assert code == 0
    assert out.strip()


def test_two_modes_still_rejected(capsys):
    """Defaulting when none is given must not relax mutual exclusion."""
    import pytest
    with pytest.raises(SystemExit) as exc:
        run([fx("sample.py"), "--headings", "--query", "hypot"], capsys)
    assert exc.value.code == 2


# --------------------------------------------- module-level constants (v0.4.2)

def test_symbol_finds_module_level_constant(capsys):
    """docs/known-issues/xread-symbol-misses-module-level-constants.md:
    rule regexes and tunables are the names an agent arrives with."""
    code, out, _ = run([fx("constants.py"), "--symbol", "SIMPLE"], capsys)
    assert code == 0
    assert 'SIMPLE = "one line"' in out


def test_constant_span_covers_multiline_rhs_and_comment(capsys):
    """A six-line regex is the case that motivated this; a span that stopped
    at the first line would be worse than not finding it."""
    code, out, _ = run([fx("constants.py"), "--symbol", "PATTERN"], capsys)
    assert code == 0
    assert "third alternative" in out          # last line of the RHS
    assert "An attached comment belongs" in out  # comment pulled in above


def test_annotated_assignment_is_found(capsys):
    code, out, _ = run([fx("constants.py"), "--symbol", "ANNOTATED"], capsys)
    assert code == 0
    assert "ANNOTATED: int = 42" in out


def test_tuple_unpacking_binds_each_name(capsys):
    for name in ("LEFT", "RIGHT"):
        code, out, _ = run([fx("constants.py"), "--symbol", name], capsys)
        assert code == 0, name
        assert 'LEFT, RIGHT = "l", "r"' in out


def test_constants_appear_in_headings(capsys):
    """The outline is how a reader learns the name exists at all."""
    _, out, _ = run([fx("constants.py"), "--headings"], capsys)
    assert "constant SIMPLE" in out
    assert "constant PATTERN" in out
    assert "constant EXTS" in out


def test_local_and_class_and_attribute_bindings_excluded(capsys):
    """Top-level only: locals aren't API, and collecting them buries the
    outline. An attribute target binds no new module-level name."""
    _, out, _ = run([fx("constants.py"), "--headings"], capsys)
    assert "LOCAL" not in out
    assert "CLASS_LEVEL" not in out
    assert "injected" not in out
    for name in ("LOCAL", "CLASS_LEVEL"):
        code, _, err = run([fx("constants.py"), "--symbol", name], capsys)
        assert code != 0, name
        assert "symbol not found" in err


def test_constants_do_not_shadow_functions(capsys):
    """Adding a kind must not disturb the existing outline ordering."""
    _, out, _ = run([fx("constants.py"), "--headings"], capsys)
    lines = out.splitlines()
    assert any("class Holder" in l for l in lines)
    assert any("function fn" in l for l in lines)
    kinds = [l.split()[1] for l in lines if len(l.split()) > 1]
    assert kinds[0] == "constant"   # source order: SIMPLE is line 5
    assert "class" in kinds and "function" in kinds


# ------------------------------------------------ v0.5.0 review fixes

def _write(tmp_path, name, text, bom=False):
    p = tmp_path / name
    p.write_bytes((b"\xef\xbb\xbf" if bom else b"") + text.encode("utf-8"))
    return str(p)


def test_bom_python_file_parses(tmp_path, capsys):
    """Windows editors save UTF-8 with a BOM; ast.parse rejected U+FEFF and
    every mode failed with a parse error."""
    p = _write(tmp_path, "bom.py", "import os\n\ndef foo():\n    return 1\n",
               bom=True)
    code, out, err = run([p, "--symbol", "foo"], capsys)
    assert code == 0, err
    assert out.splitlines()[1:] == ["def foo():", "    return 1"]


def test_bom_ts_first_line_declaration_is_found(tmp_path, capsys):
    p = _write(tmp_path, "bom.ts", "export function first() {\n  return 1;\n}\n",
               bom=True)
    code, out, _ = run([p, "--symbol", "first"], capsys)
    assert code == 0
    assert "export function first() {" in out


CONDITIONAL = """import sys

if sys.platform == "win32":
    def helper():
        return 1
else:
    def helper():
        return 2

try:
    import tomllib
    HAS_TOML = True
except ImportError:
    HAS_TOML = False

class Box:
    if sys.version_info >= (3, 11):
        def fancy(self):
            return 1
"""


def test_conditional_definitions_are_symbols(tmp_path, capsys):
    """Defs under a module-level if/try are the file's definitions; they
    used to be invisible to --symbol and --headings alike."""
    p = _write(tmp_path, "cond.py", CONDITIONAL)
    code, out, _ = run([p, "--headings"], capsys)
    assert code == 0
    assert "function helper [4-5]" in out and "function helper [7-8]" in out
    assert "constant HAS_TOML [12-12]" in out
    assert "constant HAS_TOML [14-14]" in out
    assert "function fancy" in out
    code, out, _ = run([p, "--symbol", "helper"], capsys)
    assert code == 0
    assert "return 1" in out and "return 2" in out     # both branches
    code, out, _ = run([p, "--symbol", "Box.fancy"], capsys)
    assert code == 0 and "def fancy(self):" in out


def test_code_after_a_closing_template_backtick_counts(tmp_path, capsys):
    """The line closing a multi-line template literal was skipped whole, so
    the `{` after its backtick never opened and the span ended early."""
    src = ("export function first() {\n"
           "  const q = sql(`SELECT *\n"
           "    FROM t`).then((r) => {\n"
           "    return r;\n"
           "  });\n"
           "  return q;\n"
           "}\n"
           "\n"
           "export function second() {\n"
           "  return 2;\n"
           "}\n")
    p = _write(tmp_path, "tpl.ts", src)
    code, out, _ = run([p, "--headings"], capsys)
    assert code == 0
    assert "function first [1-7]" in out
    assert "function second [9-11]" in out


def test_lines_zero_is_read_as_line_one(tmp_path, capsys):
    p = _write(tmp_path, "a.py", "x = 1\ny = 2\nz = 3\n")
    code, out, _ = run([p, "--lines", "0-2"], capsys)
    assert code == 0
    assert out.splitlines() == ["== %s:1-2 ==" % p, "x = 1", "y = 2"]


def test_directory_argument_is_named_as_such(tmp_path, capsys):
    code, out, err = run([str(tmp_path), "--headings"], capsys)
    assert code == 2 and out == ""
    assert "is a directory" in err


def test_one_line_gap_is_singular(tmp_path, capsys):
    p = _write(tmp_path, "g.py", "def a():\n    pass\n\ndef b():\n    pass\n")
    code, out, _ = run([p, "--symbol", "a", "--symbol", "b"], capsys)
    assert code == 0
    assert "… 1 line elided …" in out.splitlines()


def test_nested_fence_does_not_close_early(tmp_path, capsys):
    """A ```` block that shows a ``` block must stay open past the inner
    fence, or the `#` lines inside it become headings."""
    doc = ("# Real\n\n````markdown\n```\ncode\n```\n# Not a heading\n````\n\n"
           "## Also real\n~~~\n```\n# Still code\n~~~\n")
    p = _write(tmp_path, "d.md", doc)
    code, out, _ = run([p, "--headings"], capsys)
    assert code == 0
    names = [l.split("  ", 1)[1] for l in out.splitlines()]
    assert names == ["# Real", "## Also real"]


def test_outline_over_budget_hides_nested_before_truncating(tmp_path, capsys):
    """Cutting the outline at the budget lost the whole back half of a big
    file. Nested members go first, so every top-level symbol survives."""
    parts = []
    for c in range(6):
        parts.append("class Big%d:" % c)
        parts += ["    def method_%d_%d(self):\n        return 0" % (c, m)
                  for m in range(60)]
    parts += ["def tail_%d():\n    return 0" % f for f in range(40)]
    p = _write(tmp_path, "big.py", "\n".join(parts) + "\n")
    code, out, _ = run([p, "--headings"], capsys)
    assert code == 0
    lines = out.splitlines()
    assert xread._tokens_of(lines) <= xread.DEFAULT_MAX_TOKENS
    assert sum(1 for l in lines if " class Big" in l) == 6
    assert any("tail_39" in l for l in lines)            # the end survives
    assert lines[-1].startswith("(… 360 nested entries hidden for "
                                "--max-tokens")
    # and a budget too small even for the top level still ends in a note
    code, out, _ = run([p, "--headings", "--max-tokens", "60"], capsys)
    tight = out.splitlines()
    assert xread._tokens_of(tight) <= 60
    assert re.match(r"^\(… \d+ more outline entries elided for "
                    r"--max-tokens 60\)$", tight[-1])


# ------------------------------------------------ v0.6.0 review fixes

import pytest  # noqa: E402


def ok(argv, capsys):
    code, out, err = run(argv, capsys)
    assert code == 0, err
    return out


@pytest.mark.parametrize("name,span", [
    ("getVerseOfTheDay", (3, 7)),     # doc comment + cache(async () => {})
    ("LIST_CONFIG", (9, 12)),         # typed object literal
    ("ROTATION", (14, 18)),           # multi-line array under a doc comment
    ("GRANTING_STATUSES", (20, 23)),  # new Set([...]) across lines
])
def test_ts_module_constants_resolve(name, span, capsys):
    out = ok([fx("module_consts.ts"), "--symbol", name], capsys)
    assert out.splitlines()[0] == "== %s:%d-%d ==" % (
        fx("module_consts.ts"), span[0], span[1])


def test_ts_locals_inside_a_function_are_not_symbols(capsys):
    out = ok([fx("module_consts.ts"), "--headings"], capsys)
    assert "local" not in out and "day" not in out
    assert "constant ROTATION" in out or "ROTATION" in out


def test_markdown_closing_hashes_are_not_the_name(tmp_path, capsys):
    p = tmp_path / "doc.md"
    p.write_text("# Title #\n\nintro\n\n## Usage ##\n\nrun it\n\n# C#\n",
                 encoding="utf-8")
    out = ok([str(p), "--symbol", "Usage"], capsys)
    assert out.splitlines()[0].endswith(":5-8 ==")
    heads = ok([str(p), "--headings"], capsys)
    assert "## Usage" in heads and "Usage ##" not in heads
    assert "# C#" in heads


def test_headings_on_a_file_without_symbols_says_so(tmp_path, capsys):
    p = tmp_path / "script.py"
    p.write_text("print('hi')\n", encoding="utf-8")
    out = ok([str(p), "--headings"], capsys)
    assert out.strip() == "%s: no symbols (try --lines or --query)" % p


def test_top_below_one_is_rejected(capsys):
    with pytest.raises(SystemExit) as exc:
        xread.main([fx("sample.py"), "--query", "return", "--top", "0"])
    assert exc.value.code == 2
    assert "--top must be at least 1" in capsys.readouterr().err


def test_form_feed_does_not_shift_lines(tmp_path, capsys):
    p = tmp_path / "ff.py"
    p.write_bytes(b"import os\n\x0c\ndef target():\n    return 1\n")
    out = ok([str(p), "--symbol", "target"], capsys).splitlines()
    assert out == ["== %s:3-4 ==" % p, "def target():", "    return 1"]


def test_unicode_line_separator_in_a_string_does_not_shift_lines(tmp_path,
                                                                 capsys):
    p = tmp_path / "ls.py"
    p.write_text('S = "a b"\n\n\ndef target():\n    return 1\n',
                 encoding="utf-8")
    out = ok([str(p), "--symbol", "target"], capsys).splitlines()
    assert out[1:] == ["def target():", "    return 1"]


# ------------------------------------------------- v0.8.0 known-issue fixes

def test_ts_regex_literal_brace_does_not_swallow_file(tmp_path, capsys):
    # known-issue xread-ts-regex-literal-brace-swallows-file
    p = tmp_path / "r1.ts"
    p.write_text("const re = /\\{/g;\nexport function a() {\n  return 1;\n}\n"
                 "const d = x / 2; const e = y / 3;\n"
                 "const cls = /[/{]/;\n"
                 "function b() {\n  if (/}/.test(s)) { return 2; }\n}\n",
                 encoding="utf-8")
    out = ok([str(p), "--headings"], capsys).splitlines()
    assert out == ["%s:1  constant re [1-1]" % p,
                   "%s:2  function a [2-4]" % p,
                   "%s:5  constant d [5-5]" % p,
                   "%s:6  constant cls [6-6]" % p,
                   "%s:7  function b [7-9]" % p]


def test_ts_division_after_a_literal_is_not_a_regex(tmp_path, capsys):
    # `"8" / 2; z = {a: 1 / 3}` read `/ 2; z = {a: 1 /` as a regex: the `{`
    # vanished, the `}` stayed, and f ended a line early (conformance/).
    p = tmp_path / "d.ts"
    p.write_text('function f() {\n  y = "8" / 2; z = {a: 1 / 3};\n'
                 "  return 1;\n}\nfunction g() {\n  return 2;\n}\n",
                 encoding="utf-8")
    out = ok([str(p), "--headings"], capsys).splitlines()
    assert out == ["%s:1  function f [1-4]" % p, "%s:5  function g [5-7]" % p]


def test_ts_private_methods_and_anonymous_default_exports(tmp_path, capsys):
    # known-issue xread-ts-misses-private-methods-and-default-exports
    p = tmp_path / "r4.ts"
    p.write_text("class K {\n  #priv() { return 3; }\n}\n"
                 "export default function () {\n  return 3;\n}\n",
                 encoding="utf-8")
    out = ok([str(p), "--headings"], capsys).splitlines()
    assert out == ["%s:1  class K [1-3]" % p,
                   "%s:2    method #priv [2-2]" % p,
                   "%s:4  function default [4-6]" % p]
    out = ok([str(p), "--symbol", "K.#priv"], capsys).splitlines()
    assert out == ["== %s:2-2 ==" % p, "  #priv() { return 3; }"]
    q = tmp_path / "r5.ts"
    q.write_text("export default class extends Base {\n  m() {\n  }\n}\n",
                 encoding="utf-8")
    out = ok([str(q), "--headings"], capsys).splitlines()
    assert out == ["%s:1  class default [1-4]" % q,
                   "%s:2    method m [2-3]" % q]


def test_markdown_front_matter_comments_and_setext(tmp_path, capsys):
    # known-issue xread-markdown-front-matter-comments-read-as-headings
    p = tmp_path / "fm.md"
    p.write_text("---\ntitle: x\n# not a heading\n---\n\n"
                 "Setext Title\n============\n\n"
                 "<!--\n# commented heading\n-->\n\n## Real\n\n"
                 "text\n\n---\n\nSub\n---\nbody\n", encoding="utf-8")
    out = ok([str(p), "--headings"], capsys).splitlines()
    assert out == ["%s:6  # Setext Title" % p, "%s:13  ## Real" % p,
                   "%s:19  ## Sub" % p]
    out = ok([str(p), "--symbol", "Setext Title"], capsys).splitlines()
    assert out[0] == "== %s:6-21 ==" % p
    code, _, err = run([str(p), "--symbol", "not a heading"], capsys)
    assert code == 2 and "symbol not found" in err


def test_unparseable_file_does_not_abort_multi_file_call(tmp_path, capsys):
    # known-issue xread-one-unparseable-file-aborts-multi-file-call
    a = tmp_path / "a.py"
    a.write_text("def f():\n    pass\n", encoding="utf-8")
    bad = tmp_path / "latin1.py"
    bad.write_bytes(b"caf\xe9 = 1\ndef h():\n    pass\n")
    code, out, err = run([str(a), str(bad), "--symbol", "f"], capsys)
    assert code == 2
    assert out.splitlines() == ["== %s:1-2 ==" % a, "def f():", "    pass"]
    assert err.strip() == ("xread: %s: python parse error (line 1): "
                           "not valid UTF-8" % bad)
    code, out, _ = run([str(a), str(bad), "--headings"], capsys)
    assert code == 2
    assert out.splitlines() == [
        "%s:1  function f [1-2]" % a,
        "%s: python parse error (line 1): not valid UTF-8" % bad]
    syn = tmp_path / "syn.py"
    syn.write_text("x = 1\ndef g(:\n", encoding="utf-8")
    code, _, err = run([str(syn), "--symbol", "g"], capsys)
    assert code == 2
    assert "%s: python parse error (line 2)" % syn in err
    assert "<unknown>" not in err


def test_one_missing_symbol_keeps_the_found_ones(tmp_path, capsys):
    # known-issue xread-one-missing-symbol-discards-the-found-ones
    a = tmp_path / "a.py"
    a.write_text("def f():\n    pass\n", encoding="utf-8")
    code, out, err = run([str(a), "--symbol", "nope", "--symbol", "f"],
                         capsys)
    assert code == 2
    assert out.splitlines() == ["== %s:1-2 ==" % a, "def f():", "    pass"]
    assert err.strip() == "xread: symbol not found: nope"
    code, out, err = run([str(a), "--symbol", "nope"], capsys)
    assert (code, out) == (2, "")
    assert err.strip() == "xread: symbol not found: nope"


# ---- wave-3 papercuts (docs/known-issues/archive/xread-*.md)


def _pyfile(tmp_path):
    p = tmp_path / "a.py"
    p.write_text("def f():\n    pass\n", encoding="utf-8")
    return str(p)


@pytest.mark.parametrize("extra,msg", [
    (["--max-tokens", "-1"], "--max-tokens must be 0 (unbounded) or more"),
    (["--query", ""], "empty --query"),
    (["--query", "   "], "empty --query"),
    (["--scope"], "--scope only applies to --lines"),
    (["--lines", "1-2", "--top", "2"], "--top only applies to --query"),
    (["--query", "f", "--top", "0"], "--top must be at least 1"),
])
def test_bad_flag_values_are_usage_errors(tmp_path, capsys, extra, msg):
    with pytest.raises(SystemExit) as exc:
        xread.main([_pyfile(tmp_path)] + extra)
    assert exc.value.code == 2
    assert msg in capsys.readouterr().err


def test_top_with_query_still_works(tmp_path, capsys):
    code, out, _ = run([_pyfile(tmp_path), "--query", "pass", "--top", "1"],
                       capsys)
    assert code == 0 and "pass" in out


def test_same_file_twice_is_read_once(tmp_path, capsys, monkeypatch):
    _pyfile(tmp_path)
    monkeypatch.chdir(tmp_path)
    code, out, _ = run(["a.py", "./a.py", "--lines", "1-2"], capsys)
    assert code == 0 and out.count("def f") == 1


def test_headings_floor_has_no_zero_elided_note(tmp_path, capsys):
    p = tmp_path / "doc.md"
    p.write_text("# T\n\nbody\n", encoding="utf-8")
    code, out, _ = run([str(p), "--headings", "--max-tokens", "1"], capsys)
    assert code == 0 and "# T" in out and "elided" not in out


def test_headings_still_counts_real_elisions(tmp_path, capsys):
    p = tmp_path / "doc.md"
    p.write_text("".join("# heading number %d\n" % i for i in range(40)),
                 encoding="utf-8")
    code, out, _ = run([str(p), "--headings", "--max-tokens", "20"], capsys)
    assert code == 0 and re.search(r"\(… [1-9]\d* more outline entries", out)


@pytest.mark.parametrize("mode", [["--query", "binary"], ["--lines", "1-1"],
                                  ["--headings"]])
def test_binary_file_is_refused(tmp_path, capsys, mode):
    p = tmp_path / "bin.dat"
    p.write_bytes(bytes([0, 1, 2]) + b"binary" + bytes([255, 254]))
    code, out, err = run([str(p)] + mode, capsys)
    assert code == 2 and out == ""
    assert "bin.dat looks binary" in err


def test_output_is_lf_on_every_platform(monkeypatch):
    """Windows' text-mode stdout wrote \r\n, one wasted token a line; a
    stdout opened with newline="\r\n" behaves the same way anywhere."""
    buf = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(
        buf, encoding="cp1252", newline="\r\n"))
    assert xread.main([fx("sample.py"), "--headings"]) == 0
    sys.stdout.flush()
    assert buf.getvalue().count(b"\n") >= 2 and b"\r" not in buf.getvalue()
