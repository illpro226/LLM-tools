import os
import sqlite3
import time

import pytest

from repoindex import cli, extract


def _connect(repo):
    return sqlite3.connect(str(repo / ".repoindex" / "index.db"))


def _rows(conn, query, params=()):
    return conn.execute(query, params).fetchall()


def _touch(path, delta=5):
    future = time.time() + delta
    os.utime(path, (future, future))


# --------------------------------------------------------- per-table extraction

def test_build_creates_expected_tables(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    for table in ("files", "symbols", "refs", "imports", "inherits",
                  "implements", "tests"):
        conn.execute(f"SELECT * FROM {table} LIMIT 1")  # raises if missing


def test_python_symbols_visibility(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = {r[0]: r for r in _rows(
        conn, "SELECT qualname, kind, exported, line_start FROM symbols "
              "WHERE file = 'py/mathutil.py'")}
    assert rows["py/mathutil.py::add"][1] == "func"
    assert rows["py/mathutil.py::add"][2] == 1
    assert rows["py/mathutil.py::_scale"][2] == 0
    assert rows["py/mathutil.py::PI"][1] == "const"


def test_python_class_and_methods(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = {r[0]: r[1] for r in _rows(
        conn, "SELECT qualname, kind FROM symbols WHERE file = 'py/shapes.py'")}
    assert rows["py/shapes.py::Rectangle"] == "class"
    assert rows["py/shapes.py::Rectangle.area"] == "method"
    assert rows["py/shapes.py::Square"] == "class"


def test_python_inheritance_chain_and_abc_implements(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    inh = _rows(conn, "SELECT child, parent FROM inherits "
                       "WHERE file = 'py/shapes.py'")
    assert ("py/shapes.py::Square", "Rectangle") in inh
    impl = _rows(conn, "SELECT symbol, interface FROM implements "
                        "WHERE file = 'py/shapes.py'")
    assert ("py/shapes.py::Rectangle", "Shape") in impl


def test_python_imports_with_alias(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    imps = _rows(conn, "SELECT module, symbol, alias FROM imports "
                        "WHERE file = 'py/app.py'")
    assert ("shapes", "Square", "Sq") in imps
    assert ("mathutil", "add", None) in imps


def test_go_symbols_and_visibility(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = {r[0]: r[1] for r in _rows(
        conn, "SELECT qualname, exported FROM symbols "
              "WHERE file = 'go/mathutil/mathutil.go'")}
    assert rows["go/mathutil/mathutil.go::Add"] == 1
    assert rows["go/mathutil/mathutil.go::privateHelper"] == 0


def test_js_ts_class_interface_and_methods(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    kinds = {r[0]: r[1] for r in _rows(
        conn, "SELECT qualname, kind FROM symbols WHERE file = 'js/shapes.ts'")}
    assert kinds["js/shapes.ts::Shape"] == "interface"
    assert kinds["js/shapes.ts::Rectangle"] == "class"
    assert kinds["js/shapes.ts::Rectangle.area"] == "method"


def test_js_ts_extends_and_implements(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    inh = _rows(conn, "SELECT child, parent FROM inherits "
                       "WHERE file = 'js/shapes.ts'")
    assert ("js/shapes.ts::Square", "Rectangle") in inh
    impl = _rows(conn, "SELECT symbol, interface FROM implements "
                        "WHERE file = 'js/shapes.ts'")
    assert ("js/shapes.ts::Rectangle", "Shape") in impl


# --------------------------------------------------------------- resolution

def test_call_cycle_resolved(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT to_symbol, confidence FROM refs "
                        "WHERE from_file='py/app.py' AND to_name='pong'")
    assert rows == [("py/app.py::pong", "resolved")]
    rows = _rows(conn, "SELECT to_symbol, confidence FROM refs "
                        "WHERE from_file='py/app.py' AND to_name='ping'")
    assert ("py/app.py::ping", "resolved") in rows


def test_import_linked_call_resolved(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT to_symbol, confidence FROM refs "
                        "WHERE from_file='py/app.py' AND to_name='add'")
    assert rows == [("py/mathutil.py::add", "resolved")]


def test_dynamic_call_is_heuristic_not_dropped(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT to_name, confidence FROM refs "
                        "WHERE from_file='py/dynamic.py'")
    assert rows  # not dropped
    assert all(conf == "heuristic" for _, conf in rows)


def test_ambiguous_bare_name_is_heuristic(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT to_symbol, confidence FROM refs "
                        "WHERE from_file='py/dynamic.py' AND to_name='run'")
    assert rows == [(None, "heuristic")]
    # both candidates genuinely exist -- the ambiguity is real, not a miss
    both = _rows(conn, "SELECT qualname FROM symbols WHERE qualname LIKE '%::run'")
    assert len(both) == 2


def test_reads_and_writes_resolved(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    kinds = {r[0] for r in _rows(
        conn, "SELECT kind FROM refs WHERE from_file='py/app.py' "
              "AND to_name='counter'")}
    assert "read" in kinds
    assert "write" in kinds


def test_type_use_resolved(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT to_symbol FROM refs WHERE from_file='py/app.py' "
                        "AND kind='type-use' AND to_name='Rectangle'")
    assert rows and rows[0][0] == "py/shapes.py::Rectangle"


def test_go_structural_implements_is_heuristic(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT symbol, interface, confidence FROM implements "
                        "WHERE file LIKE 'go/shapes%'")
    assert len(rows) == 2
    assert all(conf == "heuristic" for _, _, conf in rows)


def test_dead_symbol_has_no_inbound_refs(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT * FROM refs "
                        "WHERE to_symbol = 'py/dead.py::unused_helper'")
    assert rows == []


# ------------------------------------------------------------ test seeding

def test_import_linked_test(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT source FROM tests WHERE "
                        "test_file='tests_py/test_mathutil.py' "
                        "AND target_file='py/mathutil.py'")
    assert rows == [("import",)]


def test_convention_linked_test(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT source FROM tests WHERE "
                        "test_file='tests_py/test_app.py' "
                        "AND target_file='py/app.py'")
    assert rows == [("convention",)]


def test_go_test_links(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT test_file, target_file, source FROM tests "
                        "WHERE test_file LIKE 'go/%'")
    assert ("go/mathutil/mathutil_test.go", "go/mathutil/mathutil.go",
            "convention") in rows
    assert ("go/integration/integration_test.go", "go/mathutil/mathutil.go",
            "import") in rows


# --------------------------------------------------------- incremental update

def test_update_does_not_reparse_untouched_file(repo, monkeypatch):
    cli.build(str(repo))
    calls = []
    real_extract = extract.extract

    def spy(path, source, lang=None):
        calls.append(path)
        return real_extract(path, source, lang=lang)

    monkeypatch.setattr(extract, "extract", spy)

    _touch(repo / "py" / "dead.py")  # mtime only, no content change
    changed = repo / "py" / "mathutil.py"
    changed.write_text(changed.read_text() + "\n\ndef extra():\n    return 1\n")

    cli.update(str(repo))

    reparsed = {os.path.basename(c) for c in calls}
    assert "mathutil.py" in reparsed
    assert "dead.py" not in reparsed


def test_update_hash_short_circuits_mtime_only_touch(repo, monkeypatch):
    cli.build(str(repo))
    calls = []
    real_extract = extract.extract
    monkeypatch.setattr(extract, "extract",
                          lambda p, s, lang=None: (calls.append(p),
                                                    real_extract(p, s, lang=lang))[1])

    _touch(repo / "py" / "dead.py")
    cli.update(str(repo))
    assert not calls


def test_update_reflects_new_symbol(repo):
    cli.build(str(repo))
    changed = repo / "py" / "mathutil.py"
    changed.write_text(changed.read_text() + "\n\ndef extra():\n    return 1\n")
    cli.update(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT qualname FROM symbols "
                        "WHERE qualname='py/mathutil.py::extra'")
    assert rows


def test_update_removes_deleted_file_rows(repo):
    cli.build(str(repo))
    (repo / "py" / "dead.py").unlink()
    cli.update(str(repo))
    conn = _connect(repo)
    assert _rows(conn, "SELECT * FROM files WHERE path='py/dead.py'") == []
    assert _rows(conn, "SELECT * FROM symbols WHERE file='py/dead.py'") == []


def test_update_preserves_coverage_test_rows(repo):
    """testmap-recorded coverage rows are not derivable from source; an
    update must not wipe them (db.clear_refs_and_derived exception)."""
    cli.build(str(repo))
    conn = _connect(repo)
    conn.execute("INSERT INTO tests (test_file, target_file, source) "
                 "VALUES ('tests_py/test_mathutil.py', 'py/app.py', "
                 "'coverage')")
    conn.commit()
    conn.close()

    changed = repo / "py" / "mathutil.py"
    changed.write_text(changed.read_text() + "\n\ndef extra():\n    return 1\n")
    cli.update(str(repo))

    conn = _connect(repo)
    rows = _rows(conn, "SELECT source FROM tests WHERE "
                        "test_file='tests_py/test_mathutil.py' "
                        "AND target_file='py/app.py'")
    assert rows == [("coverage",)]


def test_update_drops_coverage_rows_for_removed_files(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    conn.execute("INSERT INTO tests (test_file, target_file, source) "
                 "VALUES ('tests_py/test_mathutil.py', 'py/dead.py', "
                 "'coverage')")
    conn.commit()
    conn.close()

    (repo / "py" / "dead.py").unlink()
    cli.update(str(repo))

    conn = _connect(repo)
    assert _rows(conn, "SELECT * FROM tests WHERE source='coverage'") == []


class _CountingConn:
    """sqlite3.Connection can't be monkeypatched directly (immutable C type);
    wrap it instead so `.commit()` calls can be counted."""

    def __init__(self, inner, commits):
        self._inner = inner
        self._commits = commits

    def commit(self):
        self._commits.append(1)
        return self._inner.commit()

    def __getattr__(self, name):
        return getattr(self._inner, name)


def test_build_is_one_transaction(repo, monkeypatch):
    from repoindex import db as dbmod
    commits = []
    real_connect = dbmod.connect
    monkeypatch.setattr(dbmod, "connect",
                          lambda p: _CountingConn(real_connect(p), commits))
    cli.build(str(repo))
    assert len(commits) == 1


def test_update_is_one_transaction(repo, monkeypatch):
    cli.build(str(repo))
    from repoindex import db as dbmod
    commits = []
    real_connect = dbmod.connect
    monkeypatch.setattr(dbmod, "connect",
                          lambda p: _CountingConn(real_connect(p), commits))
    changed = repo / "py" / "mathutil.py"
    changed.write_text(changed.read_text() + "\n\ndef extra():\n    return 1\n")
    cli.update(str(repo))
    assert len(commits) == 1


# ------------------------------------------------------------------- status

def test_status_fresh_after_build(repo, capsys):
    cli.build(str(repo))
    capsys.readouterr()
    code = cli.status(str(repo))
    out = capsys.readouterr().out
    assert code == 0
    assert "fresh" in out
    assert "python:" in out


def test_status_stale_after_edit(repo, capsys):
    cli.build(str(repo))
    capsys.readouterr()
    _touch(repo / "py" / "mathutil.py")
    code = cli.status(str(repo))
    out = capsys.readouterr().out
    assert code == 0
    assert "stale" in out


def test_status_no_index_is_clear_error(repo, capsys):
    code = cli.status(str(repo))
    out = capsys.readouterr().out
    assert code == 1
    assert "build" in out


# ---------------------------------------------------------------------- sql

def test_sql_select_column_aligned(repo, capsys):
    cli.build(str(repo))
    capsys.readouterr()
    code = cli.sql(str(repo), "SELECT path FROM files WHERE path='py/mathutil.py'")
    out = capsys.readouterr().out
    assert code == 0
    lines = out.splitlines()
    assert lines[0].strip() == "path"
    assert "py/mathutil.py" in lines[2]


def test_sql_output_has_no_padding_waste(repo, capsys):
    """Each column was padded to its widest whole value: a multi-line
    sqlite_master.sql made ~65% of the output trailing spaces (known-issue
    repoindex-sql-output-padded-with-whitespace)."""
    cli.build(str(repo))
    capsys.readouterr()
    assert cli.sql(str(repo), "SELECT name, sql FROM sqlite_master") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines and not [ln for ln in lines if ln != ln.rstrip()]
    longest_sql_line = max(len(ln) for ln in lines[2:])
    assert len(lines[1]) < 60 and longest_sql_line < 120
    assert any(ln.startswith(" ") and "path TEXT" in ln for ln in lines)


@pytest.mark.parametrize("stmt", [
    "DELETE FROM files",
    "UPDATE files SET path='x'",
    "DROP TABLE files",
    "INSERT INTO files VALUES ('x','python',0,'h')",
])
def test_sql_rejects_writes(repo, capsys, stmt):
    cli.build(str(repo))
    capsys.readouterr()
    code = cli.sql(str(repo), stmt)
    err = capsys.readouterr().err
    assert code != 0
    assert "read-only" in err


# ------------------------------------------------------------- library surface

def test_extract_is_pure_and_standalone():
    ef = extract.extract("standalone.py", "def f():\n    return 1\n")
    assert ef.symbols[0].qualname == "standalone.py::f"
    assert ef.language == "python"


def test_extract_takes_content_not_a_real_path(tmp_path):
    missing = str(tmp_path / "does_not_exist_on_disk.py")
    ef = extract.extract(missing, "def g():\n    pass\n")
    assert ef.symbols[0].qualname == f"{missing}::g"


# --------------------------------------------------- extraction regressions

def test_js_braces_in_comments_do_not_corrupt_depth():
    src = (
        "// helper { brace inside a line comment\n"
        "/* and one inside a block comment } */\n"
        "export function foo() {\n"
        "  return 1;\n"
        "}\n"
        "export function bar() {\n"
        "  return 2;\n"
        "}\n"
    )
    ef = extract.extract("a.js", src)
    names = {s.qualname for s in ef.symbols}
    assert "a.js::foo" in names
    assert "a.js::bar" in names


def test_python_module_level_call_is_a_ref():
    ef = extract.extract("m.py", "def create():\n    return 1\n\napp = create()\n")
    assert ("create", "call") in {(r.to_name, r.kind) for r in ef.refs}


def test_python_class_body_call_is_a_ref():
    src = "def factory():\n    return []\n\nclass C:\n    items = factory()\n"
    ef = extract.extract("m.py", src)
    assert ("factory", "call") in {(r.to_name, r.kind) for r in ef.refs}


def test_python_nested_def_refs_not_double_counted():
    src = (
        "def target():\n    return 1\n\n"
        "if True:\n"
        "    def wrapper():\n"
        "        return target()\n"
    )
    ef = extract.extract("m.py", src)
    assert len([r for r in ef.refs if r.to_name == "target"]) == 1


def test_python_local_shadowing_does_not_resolve():
    # Known-issue repoindex-local-var-shadowing-resolved-ref: a call through
    # a function-local variable must not resolve to an unrelated repo-wide
    # symbol of the same name. The call becomes <dynamic> (heuristic).
    from repoindex import resolve
    lib = extract.extract(
        "other/extractors.py", "def extract(src):\n    return src\n")
    use = extract.extract(
        "tool/main.py",
        "def pick():\n    return len\n\n"
        "def run(src):\n"
        "    extract = pick()\n"
        "    return extract(src)\n")
    rows = resolve.resolve_refs([lib, use])
    assert not [r for r in rows
                if r.file == "tool/main.py" and r.to_name == "extract"]
    dyn = [r for r in rows
           if r.file == "tool/main.py" and r.to_name == "<dynamic>"]
    assert dyn and all(r.confidence == "heuristic" for r in dyn)


def test_python_call_through_parameter_is_dynamic():
    ef = extract.extract(
        "m.py", "def apply(fn, x):\n    return fn(x)\n")
    assert ("fn", "call") not in {(r.to_name, r.kind) for r in ef.refs}
    assert ("<dynamic>", "call") in {(r.to_name, r.kind) for r in ef.refs}


def test_python_local_assignment_shadows_module_var_refs():
    # `x = ...` inside a function without `global` binds a local; it is not
    # a write to the module-level `x` (and later reads are local too).
    src = "x = 1\n\ndef f():\n    x = 2\n    return x\n\ndef g():\n    global x\n    x = 3\n"
    ef = extract.extract("m.py", src)
    writes = [r for r in ef.refs if r.to_name == "x" and r.kind == "write"]
    assert [w.line for w in writes] == [9]  # only the `global x` write


def test_ts_local_shadowing_does_not_resolve():
    # Same known issue as the Python case, JS/TS side: a call through a
    # function-local binding must not resolve to an unrelated repo-wide
    # symbol of the same name.
    from repoindex import resolve
    lib = extract.extract(
        "other/extractors.ts",
        "export function extract(src: string) {\n  return src;\n}\n")
    use = extract.extract(
        "tool/main.ts",
        "function pick() {\n  return null;\n}\n"
        "export function run(src) {\n"
        "  const extract = pick();\n"
        "  return extract(src);\n"
        "}\n")
    rows = resolve.resolve_refs([lib, use])
    assert not [r for r in rows
                if r.file == "tool/main.ts" and r.to_name == "extract"]
    dyn = [r for r in rows
           if r.file == "tool/main.ts" and r.to_name == "<dynamic>"]
    assert dyn and all(r.confidence == "heuristic" for r in dyn)
    # the un-shadowed call on the binding line itself is still a real ref
    assert [r for r in rows
            if r.file == "tool/main.ts" and r.to_name == "pick"]


def test_ts_call_through_parameter_is_dynamic():
    ef = extract.extract(
        "m.ts", "export function apply(fn, x) {\n  return fn(x);\n}\n")
    calls = {(r.to_name, r.kind) for r in ef.refs}
    assert ("fn", "call") not in calls
    assert ("<dynamic>", "call") in calls


def test_ts_one_liner_arrow_param_is_dynamic():
    ef = extract.extract("m.ts", "export const call = (fn) => fn(1);\n")
    calls = {r.to_name for r in ef.refs if r.kind == "call"}
    assert "fn" not in calls
    assert "<dynamic>" in calls


def test_ts_import_binding_is_not_shadowed():
    src = ("import { add } from './mathutil';\n"
           "export function run() {\n  return add(1, 2);\n}\n")
    ef = extract.extract("m.ts", src)
    assert ("add", "call") in {(r.to_name, r.kind) for r in ef.refs}


def test_ts_local_in_anonymous_callback_is_dynamic():
    src = ("describe('x', () => {\n"
           "  const extract = pick();\n"
           "  extract(1);\n"
           "});\n")
    ef = extract.extract("m.test.ts", src)
    calls = {(r.to_name, r.line) for r in ef.refs if r.kind == "call"}
    assert ("extract", 3) not in calls
    assert ("<dynamic>", 3) in calls
    assert ("pick", 2) in calls


def test_go_local_shadowing_call_is_dynamic():
    src = ("package m\n\n"
           "func pick() func(int) int {\n"
           "\treturn nil\n"
           "}\n\n"
           "func run(x int) int {\n"
           "\textract := pick()\n"
           "\treturn extract(x)\n"
           "}\n")
    ef = extract.extract("m.go", src)
    calls = {(r.to_name, r.line) for r in ef.refs if r.kind == "call"}
    assert ("extract", 9) not in calls
    assert ("<dynamic>", 9) in calls
    assert ("pick", 8) in calls


def test_go_call_through_param_or_receiver_is_dynamic():
    src = ("package m\n\n"
           "func (s *Server) apply(fn func()) {\n"
           "\tfn()\n"
           "\ts.draw()\n"
           "}\n")
    ef = extract.extract("m.go", src)
    calls = {r.to_name for r in ef.refs if r.kind == "call"}
    assert calls == {"<dynamic>"}


def test_go_import_qualified_call_still_resolves(repo):
    cli.build(str(repo))
    conn = _connect(repo)
    rows = _rows(conn, "SELECT to_symbol, confidence FROM refs "
                        "WHERE from_file='go/app/app.go' "
                        "AND to_name='mathutil.Add'")
    assert rows == [("go/mathutil/mathutil.go::Add", "resolved")]


def test_package_import_links_named_modules():
    # known-issue repoindex-package-module-tests-not-linked: a test doing
    # `from pkg import mod` must link to pkg/__init__.py and pkg/mod.py,
    # not silently produce no row (pkg.py doesn't exist).
    from repoindex import resolve
    files = [
        extract.extract("tool/pkg/__init__.py", ""),
        extract.extract("tool/pkg/extract.py", "def extract():\n    return 1\n"),
        extract.extract("tool/pkg/other.py", "def o():\n    return 2\n"),
        extract.extract(
            "tool/tests/test_pkg.py",
            "from pkg import extract\n\n"
            "def test_x():\n    assert extract.extract() == 1\n"),
    ]
    links = {(l.test_file, l.target_file, l.source)
             for l in resolve.seed_tests(files)}
    assert ("tool/tests/test_pkg.py", "tool/pkg/extract.py", "import") in links
    assert ("tool/tests/test_pkg.py", "tool/pkg/__init__.py", "import") in links
    # only the named module is linked, not every module in the package
    assert not any(t == "tool/pkg/other.py" for _, t, _ in links)


def test_python_whole_module_import_resolves():
    from repoindex import resolve
    lib = extract.extract("lib.py", "def add(a, b):\n    return a + b\n")
    use = extract.extract(
        "use.py", "import lib\n\ndef run():\n    return lib.add(1, 2)\n")
    rows = [r for r in resolve.resolve_refs([lib, use])
            if r.to_name == "lib.add"]
    assert rows
    assert rows[0].to_symbol == "lib.py::add"
    assert rows[0].confidence == "resolved"


# ------------------------------------------------------------- housekeeping

def test_gitignore_gets_entry(repo):
    cli.build(str(repo))
    gi = (repo / ".gitignore").read_text()
    assert ".repoindex/" in gi


def test_gitignore_not_duplicated_on_rebuild(repo):
    cli.build(str(repo))
    cli.build(str(repo))
    gi = (repo / ".gitignore").read_text()
    assert gi.count(".repoindex/") == 1


# --------------------------------------------------------------- determinism

def test_build_is_deterministic(repo):
    cli.build(str(repo))
    conn1 = _connect(repo)
    snap1 = sorted(_rows(conn1, "SELECT qualname, kind, file, line_start "
                                 "FROM symbols"))
    conn1.close()

    cli.build(str(repo))
    conn2 = _connect(repo)
    snap2 = sorted(_rows(conn2, "SELECT qualname, kind, file, line_start "
                                 "FROM symbols"))
    conn2.close()

    assert snap1 == snap2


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
        cli._pin_utf8()
        assert _sys.stdout.encoding.lower().replace("-", "") == "utf8"
        assert _sys.stderr.encoding.lower().replace("-", "") == "utf8"
    finally:
        _sys.stdout, _sys.stderr = saved


# ------------------------------------------------ v0.x review fixes

def test_bom_python_file_is_indexed(tmp_path):
    """A BOM is U+FEFF to ast.parse: the file indexed with no symbols."""
    (tmp_path / "bom.py").write_bytes(b"\xef\xbb\xbfdef bomfn():\n    return 2\n")
    cli.build(str(tmp_path))
    conn = _connect(tmp_path)
    assert _rows(conn, "SELECT qualname FROM symbols") == [("bom.py::bomfn",)]


def test_sql_under_a_hash_in_the_path_stays_read_only(tmp_path, capsys):
    """Unquoted, `#` began the URI fragment: `?mode=ro` was dropped, an
    empty db named after the truncated path was created beside the repo,
    and the query failed with "no such table"."""
    repo = tmp_path / "C#proj"
    repo.mkdir()
    (repo / "m.py").write_text("def a():\n    return 1\n", encoding="utf-8")
    cli.build(str(repo))
    capsys.readouterr()
    before = sorted(os.listdir(tmp_path))
    assert cli.sql(str(repo), "SELECT qualname FROM symbols") == 0
    assert "m.py::a" in capsys.readouterr().out
    assert sorted(os.listdir(tmp_path)) == before       # nothing created


def test_non_utf8_gitignore_does_not_abort_the_build(tmp_path):
    """A Latin-1 .gitignore raised UnicodeDecodeError and aborted the build;
    and a directory pattern (`skipme/`) never pruned the directory, so every
    source file beneath it was indexed."""
    (tmp_path / ".gitignore").write_bytes(b"# caf\xe9\nskipme/\n")
    (tmp_path / "skipme").mkdir()
    (tmp_path / "skipme" / "x.py").write_text("def x(): pass\n",
                                               encoding="utf-8")
    (tmp_path / "keep.py").write_text("def k(): pass\n", encoding="utf-8")
    cli.build(str(tmp_path))
    conn = _connect(tmp_path)
    assert _rows(conn, "SELECT path FROM files") == [("keep.py",)]


# ------------------------------------------------ v0.1.7 review fixes

def test_symbols_after_a_multiline_template_literal_are_found():
    """A `{` inside a template literal raised the depth for good, and every
    later top-level declaration was lost (xread had the fix; this copy of
    the scanner did not)."""
    src = ("const html = `\n  <div>{</div>\n`;\n"
           "export function after() { return 1; }\n"
           "const t = `\n{`; export function same() {}\n"
           "export function last() {}\n")
    ef = extract.extract("t.js", src, "javascript")
    got = [(s.qualname.split("::")[-1], s.line_start) for s in ef.symbols]
    assert ("after", 4) in got and ("last", 7) in got, got


def test_form_feed_does_not_shift_js_lines():
    src = ("const a = 1;\n\x0c\nexport function target() {\n  return 1;\n"
           "}\nexport function b() {}\n")
    ef = extract.extract("t.ts", src, "typescript")
    got = [(s.qualname.split("::")[-1], s.line_start) for s in ef.symbols]
    assert got == [("target", 3), ("b", 6)]


def test_bom_gitignore_keeps_its_first_rule(tmp_path):
    (tmp_path / ".gitignore").write_bytes(b"\xef\xbb\xbfsecret.py\n")
    (tmp_path / "secret.py").write_text("def s(): pass\n", encoding="utf-8")
    (tmp_path / "keep.py").write_text("def k(): pass\n", encoding="utf-8")
    cli.build(str(tmp_path))
    conn = _connect(tmp_path)
    assert _rows(conn, "SELECT path FROM files") == [("keep.py",)]


def test_rust_symbols_have_spans_and_qualified_methods():
    src = ("pub struct Doc {\n    t: String,\n}\n\n"
           "impl Doc {\n    pub fn new() -> Self {\n"
           "        let c = '{';\n        Doc { t: String::new() }\n    }\n}\n\n"
           "fn helper() {}\n")
    ef = extract.extract("a.rs", src)
    assert ef.language == "rust"
    spans = {s.qualname: (s.kind, s.line_start, s.line_end, s.exported)
             for s in ef.symbols}
    assert spans == {
        "a.rs::Doc": ("class", 1, 3, True),
        "a.rs::Doc.new": ("method", 6, 9, True),
        "a.rs::helper": ("func", 12, 12, False),
    }


# --------------------------------------------- v0.1.12 JS/TS/Go spans

def _spans(path, src):
    return {s.qualname.split("::")[-1]: (s.line_start, s.line_end)
            for s in extract.extract(path, src).symbols}


def test_js_and_go_funcs_span_their_body():
    """Every JS/TS/Go symbol had line_end == line_start, so codediff read a
    body edit as 'module-level code changed' (known-issue
    repoindex-js-ts-go-symbol-spans-are-one-line)."""
    js = ("export function compute(x) {\n  const y = x * 2;\n"
          "  return y + 1;\n}\n")
    go = ("package m\n\nfunc Compute(x int) int {\n\ty := x * 2\n"
          "\treturn y + 1\n}\n")
    assert _spans("m.js", js) == {"compute": (1, 4)}
    assert _spans("m.go", go) == {"Compute": (3, 6)}


def test_ts_spans_for_classes_methods_and_arrows():
    src = ("const arrow = (a) => a + 1;\n"            # 1
           "const block = (a) => {\n"                  # 2
           "  return `x ${a} {`;\n};\n"                # 3-4
           "export class C extends B {\n"              # 5
           "  m(a: string): string {\n    return a;\n  }\n"  # 6-8
           "  n() { return '}'; }\n"                   # 9
           "}\n"                                       # 10
           "export function wrapped(\n  a: number,\n) {\n"  # 11-13
           "  return a / 2 / 3;\n}\n")                 # 14-15
    assert _spans("t.ts", src) == {
        "arrow": (1, 1), "block": (2, 4), "C": (5, 10), "C.m": (6, 8),
        "C.n": (9, 9), "wrapped": (11, 15)}


def test_js_regex_literal_braces_do_not_skew_depth():
    """`{` inside a regex literal counted as code: the depth never came back
    to 0 and every later top-level declaration was lost."""
    src = ("const re = /\\{/;\n"
           "function after(s) {\n"
           "  if (re.test(s)) { return /[{/]/g.exec(s); }\n"
           "  return s.split(/}/);\n}\n"
           "function last() { return 1; }\n")
    assert _spans("r.js", src) == {"after": (2, 5), "last": (6, 6)}


def test_js_jsx_closing_tag_and_division_after_literal_are_not_regexes():
    """`</p>{b && <i/>}` opened a regex at `/p>` that ate the `{` (a `<`
    preceded it), and `"8" / 2 ... 1 / 3` one that ate a `}`; both skewed
    the depth. The other three scanner copies already read them as code
    (conformance/)."""
    src = ("function a() {\n"
           "  return <p>x</p>{b && <i/>};\n"
           "}\n"
           "function c() {\n"
           '  const o = {k: "8" / 2 }; const d = 1 / 3;\n'
           "}\n"
           "function e() { return 1; }\n")
    assert _spans("r.jsx", src) == {"a": (1, 3), "c": (4, 6), "e": (7, 7)}


def test_go_spans_skip_strings_runes_and_raw_strings():
    src = ("package m\n\n"
           "func Compute(x int) int {\n"   # 3
           "\ts := \"}\"\n\tr := '{'\n"
           "\t_ = `{\nfunc Fake() {\n`\n"   # 6-8: raw string, not a decl
           "\treturn len(s) + int(r)\n}\n"  # 9-10
           "\ntype ID int\n\n"              # 12
           "type S struct {\n\tA int\n}\n"  # 14-16
           "\nfunc (s *S) M(\n\tx int,\n) int {\n\treturn x\n}\n")  # 18-22
    assert _spans("m.go", src) == {
        "Compute": (3, 10), "ID": (12, 12), "S": (14, 16), "S.M": (18, 22)}


# ------------------------------------------------- index file robustness

def _n_files(repo):
    """Closes its connection: on Windows an open handle blocks os.replace."""
    conn = _connect(repo)
    try:
        return _rows(conn, "SELECT COUNT(*) FROM files")[0][0]
    finally:
        conn.close()


def _write_bad_index(repo, kind):
    db = repo / ".repoindex" / "index.db"
    if kind == "garbage":
        db.write_text("not a database\n")
    elif kind == "empty":
        db.write_bytes(b"")
    elif kind == "truncated":
        db.write_bytes(db.read_bytes()[:4096])
    return db


@pytest.mark.parametrize("kind", ["garbage", "empty", "truncated"])
def test_status_on_corrupt_index_is_one_line_error(repo, capsys, kind):
    cli.build(str(repo))
    _write_bad_index(repo, kind)
    capsys.readouterr()
    rc = cli.status(str(repo))
    err = capsys.readouterr().err.strip()
    assert rc == 2
    assert len(err.splitlines()) == 1
    assert "index.db" in err and "repoindex build" in err


@pytest.mark.parametrize("kind", ["garbage", "empty", "truncated"])
def test_sql_on_corrupt_index_says_to_rebuild(repo, capsys, kind):
    """Printed a bare `repoindex sql: file is not a database`, which reads
    like a bad query rather than a broken index."""
    cli.build(str(repo))
    _write_bad_index(repo, kind)
    capsys.readouterr()
    rc = cli.sql(str(repo), "SELECT path FROM files")
    err = capsys.readouterr().err.strip()
    assert rc == 2
    assert len(err.splitlines()) == 1
    assert "index.db" in err and "repoindex build" in err


def test_sql_query_error_on_a_good_index_has_no_rebuild_hint(repo, capsys):
    cli.build(str(repo))
    capsys.readouterr()
    assert cli.sql(str(repo), "SELECT nope FROM files") == 2
    err = capsys.readouterr().err
    assert "no such column" in err and "build" not in err


@pytest.mark.parametrize("kind", ["garbage", "empty", "truncated"])
def test_update_on_corrupt_index_rebuilds(repo, capsys, kind):
    cli.build(str(repo))
    n = _n_files(repo)
    _write_bad_index(repo, kind)
    assert cli.update(str(repo)) == 0
    assert _n_files(repo) == n


def test_index_db_as_directory_is_one_line_error(repo, capsys):
    (repo / ".repoindex" / "index.db").mkdir(parents=True)
    for fn in (cli.build, cli.update, cli.status):
        capsys.readouterr()
        assert fn(str(repo)) == 2
        err = capsys.readouterr().err.strip()
        assert len(err.splitlines()) == 1 and "index.db" in err
    assert cli.sql(str(repo), "select 1") == 2


def test_build_never_exposes_an_empty_index(repo, monkeypatch):
    """Mid-build, the old index must still be the one at index.db."""
    cli.build(str(repo))
    n = _n_files(repo)
    seen = []
    real = cli._run_repo_wide

    def spy(conn, all_files, root):
        seen.append(_n_files(repo))
        return real(conn, all_files, root)

    monkeypatch.setattr(cli, "_run_repo_wide", spy)
    cli.build(str(repo))
    assert seen == [n]
    assert [p.name for p in (repo / ".repoindex").iterdir()] == ["index.db"]


def test_interrupted_build_keeps_old_index_and_no_temp(repo, monkeypatch):
    cli.build(str(repo))
    n = _n_files(repo)

    def boom(*a):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_run_repo_wide", boom)
    with pytest.raises(KeyboardInterrupt):
        cli.build(str(repo))
    assert _n_files(repo) == n
    assert [p.name for p in (repo / ".repoindex").iterdir()] == ["index.db"]


def test_concurrent_builds_all_succeed(repo):
    import subprocess
    import sys
    entry = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "repoindex.py")
    procs = [subprocess.Popen([sys.executable, entry, "--root", str(repo),
                               "build"], stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True)
             for _ in range(3)]
    results = [(p.wait(), p.stderr.read()) for p in procs]
    for p in procs:
        p.stdout.close()
        p.stderr.close()
    assert all(rc == 0 for rc, _ in results), results
    assert not any("Traceback" in err for _, err in results)
    assert _n_files(repo) > 0


# ------------------------------------------------------------ root resolution

def test_missing_root_is_an_error_and_creates_nothing(tmp_path, capsys):
    target = tmp_path / "nope" / "deeper"
    assert cli.main(["--root", str(target), "build"]) == 2
    err = capsys.readouterr().err.strip()
    assert err == f"repoindex: --root {target}: not a directory"
    assert not (tmp_path / "nope").exists()


def test_file_root_is_an_error(tmp_path, capsys):
    f = tmp_path / "f.txt"
    f.write_text("x\n")
    assert cli.main(["--root", str(f), "build"]) == 2
    assert "not a directory" in capsys.readouterr().err


def _git_init(path):
    import subprocess
    subprocess.run(["git", "init", "-q", str(path)], check=True)


def test_subdir_run_uses_the_repo_root(tmp_path, monkeypatch, capsys):
    _git_init(tmp_path)
    (tmp_path / "a.py").write_text("def a():\n    pass\n")
    sub = tmp_path / "sub"
    sub.mkdir()
    (sub / "s.py").write_text("def s():\n    pass\n")
    monkeypatch.chdir(sub)
    assert cli.main(["build"]) == 0
    assert (tmp_path / ".repoindex" / "index.db").exists()
    assert not (sub / ".repoindex").exists()
    assert not (sub / ".gitignore").exists()
    assert cli.main(["status"]) == 0
    assert "fresh" in capsys.readouterr().out
    conn = _connect(tmp_path)
    assert sorted(r[0] for r in _rows(conn, "SELECT path FROM files")) == \
        ["a.py", "sub/s.py"]
    conn.close()


def test_outside_any_repo_refuses_without_root(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    d = tmp_path / "plain"
    d.mkdir()
    (d / "x.py").write_text("x = 1\n")
    monkeypatch.chdir(d)
    assert cli.main(["update"]) == 2
    assert "--root" in capsys.readouterr().err
    assert not (d / ".repoindex").exists() and not (d / ".gitignore").exists()


def test_non_git_tree_finds_nearest_existing_index(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    top = tmp_path / "plain"
    (top / "sub").mkdir(parents=True)
    (top / "a.py").write_text("def a():\n    pass\n")
    cli.build(str(top))
    monkeypatch.chdir(top / "sub")
    assert cli.main(["status"]) == 0
    assert not (top / "sub" / ".repoindex").exists()


# ---------------------------------------------------------- parse failures

def _unparsable_repo(tmp_path):
    (tmp_path / "broken.py").write_text("def ok(:\n  pass\n")
    (tmp_path / "deep.py").write_text(
        "x = " + "(" * 5000 + "1" + ")" * 5000 + "\n")
    (tmp_path / "ok.py").write_text("def f():\n    return 1\n")
    return tmp_path


def test_extract_records_parse_error():
    ef = extract.extract("b.py", "def ok(:\n  pass\n")
    assert ef.symbols == [] and ef.parse_error.startswith("SyntaxError: line 1")
    assert extract.extract("g.py", "def g():\n    pass\n").parse_error is None


def test_unparsable_files_are_recorded_and_reported(tmp_path, capsys):
    repo = _unparsable_repo(tmp_path)
    cli.build(str(repo))
    assert "2 file(s) could not be parsed" in capsys.readouterr().out
    conn = _connect(repo)
    assert sorted(r[0] for r in _rows(conn, "SELECT file FROM parse_errors")) \
        == ["broken.py", "deep.py"]
    conn.close()
    cli.status(str(repo))
    assert "2 file(s) could not be parsed" in capsys.readouterr().out


def test_update_clears_parse_error_once_file_is_fixed(tmp_path, capsys):
    repo = _unparsable_repo(tmp_path)
    cli.build(str(repo))
    broken = repo / "broken.py"
    broken.write_text("def ok():\n    pass\n")
    _touch(broken)
    capsys.readouterr()
    cli.update(str(repo))
    assert "1 file(s) could not be parsed" in capsys.readouterr().out
    conn = _connect(repo)
    assert _rows(conn, "SELECT file FROM parse_errors") == [("deep.py",)]
    assert ("broken.py::ok",) in _rows(conn, "SELECT qualname FROM symbols")
    conn.close()


def test_status_on_index_without_parse_errors_table(repo, capsys):
    cli.build(str(repo))
    conn = _connect(repo)
    conn.execute("DROP TABLE parse_errors")
    conn.commit()
    conn.close()
    capsys.readouterr()
    assert cli.status(str(repo)) == 0
    assert "predates parse-error tracking" in capsys.readouterr().out
